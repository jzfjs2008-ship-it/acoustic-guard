#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核心引擎自动化测试（无需 pytest，直接运行）。

运行: python tests/test_core.py
"""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.audio import (synth, synth_noise, synth_device, mix_at_snr,
                        STATES, detect_switch_envelope, Sampler)
from core.features import extract, log_mel_spectrogram
from core.classifier import train_default_classifier, StateSmoother
from core.engine import AcousticEngine

PASS, FAIL = 0, 0


def check(name, condition):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}")


def test_classifier():
    print("\n[四态分类器]")
    clf = train_default_classifier(n_per_state=60)
    correct = 0
    total = 0
    for si, state in enumerate(STATES):
        for k in range(20):
            x = extract(Sampler().collect(synth(state, seed=50000 + si * 100 + k)))
            correct += int(clf.predict(x) == state)
            total += 1
    check(f"四态分类准确率 >= 95% (实测 {correct/total*100:.0f}%)", correct / total >= 0.95)


def test_point_check():
    print("\n[点检模式]")
    eng = AcousticEngine()
    eng.add_device("P1", "测试泵")
    eng.set_baseline("P1", [synth("loaded", seed=100 + k) for k in range(12)])
    for state in STATES:
        r = eng.check("P1", synth(state, seed=600 + STATES.index(state)))
        check(f"点检正确识别 {state}", r.state == state)
    r_fault = eng.check("P1", synth("fault", seed=99))
    check("故障态结论为异常", r_fault.verdict == "异常")


def test_monitor():
    print("\n[统一监听判断]")
    eng = AcousticEngine()
    eng.add_device("F1", "风机")
    for i in range(3):
        eng.register_node(f"N{i}", "F1")
    for state in ["idle", "loaded", "fault"]:
        reports = []
        for i in range(3):
            rep = eng.node_report(f"N{i}", synth(state, seed=700 + i))
            reports.append(np.array(rep["report"]))
        r = eng.judge_device("F1", reports)
        check(f"融合判断正确识别 {state}", r["state"] == state)
    check("全局状态表已生成", "F1" in eng.global_state())


def test_switch():
    print("\n[开关机事件]")
    check("启停音频触发事件", detect_switch_envelope(synth("start_stop", seed=1)))
    check("稳态音频不误触发", not detect_switch_envelope(synth("loaded", seed=2)))


def test_migration():
    print("\n[特征库迁移]")
    eng = AcousticEngine()
    eng.add_device("D1", "设备1")
    eng.set_baseline("D1", [synth("loaded", seed=k) for k in range(5)])
    eng.check("D1", synth("fault", seed=9))
    path = os.path.join(tempfile.gettempdir(), "test_feature_lib.json")
    exp = eng.export_library(path)
    ok, pkg = eng.verify_library(path)
    check("导出包完整性校验通过", ok)
    check("导出包含设备关联快照与事件", pkg is not None and
          len(pkg["device_index"]) == 1 and len(pkg["events"]) >= 1)

    eng2 = AcousticEngine()
    imp = eng2.import_library(path)
    check("导入恢复设备", imp["devices"] == 1)
    check("导入恢复基线", imp["baselines"] == 1)
    check("导入恢复分类器", imp["classifier"])

    # 回归：事件时间戳保留（须在 check 产生新事件之前取导入的事件）
    src_event = next(e for e in eng.events() if e["device_id"] == "D1")
    restored = next(e for e in eng2.events() if e["source"] == "point_check")
    check("迁移保留原始事件时间戳", restored["ts_utc"] == src_event["ts_utc"])

    r = eng2.check("D1", synth("idle", seed=3))
    check("导入后分类器可用", r.state == "idle")
    before = len(eng2.events())
    eng2.import_library(path)   # 二次导入
    check("重复导入事件幂等（不翻倍）", len(eng2.events()) == before)
    os.remove(path)


def test_library_links():
    print("\n[设备库/特征库关联]")
    src = AcousticEngine()
    src.add_device("SRC1", "源泵", "泵", "一车间")
    src.register_node("N-SRC1", "SRC1", "A区")
    src.set_baseline("SRC1", [synth("loaded", seed=k) for k in range(5)])
    src.check("SRC1", synth("fault", seed=8))
    src.set_feedback(src.events("SRC1")[0]["id"], "normal", "人工复核正常")

    device_path = os.path.join(tempfile.gettempdir(), "test_device_lib.json")
    feature_path = os.path.join(tempfile.gettempdir(), "test_feature_linked.json")
    src.export_device_library(device_path)
    src.export_library(feature_path)

    ok_device, device_pkg = src.verify_device_library(device_path)
    ok_feature, feature_pkg = src.verify_library(feature_path)
    check("设备库/特征库校验通过", ok_device and ok_feature)
    check("设备库不含声纹特征", "baselines" not in device_pkg and "events" not in device_pkg)
    check("特征库不替代设备台账", "devices" not in feature_pkg and "device_index" in feature_pkg)

    dst = AcousticEngine()
    dev_imp = dst.import_device_library(device_path)
    check("设备库导入恢复设备与节点", dev_imp["devices"] == 1 and dev_imp["nodes"] == 1)
    check("设备库导入不恢复特征", dst.store.load_baseline("SRC1") is None and len(dst.events()) == 0)
    feat_imp = dst.import_library(feature_path, link_policy="strict")
    check("严格关联导入特征成功", feat_imp["baselines"] == 1 and feat_imp["events"] >= 1)
    check("迁移保留人工反馈", dst.events("SRC1")[0]["feedback"] == "normal")
    check("关联状态健康", dst.migration_link_status()["healthy"])

    empty = AcousticEngine()
    try:
        empty.import_library(feature_path, link_policy="strict")
        check("严格模式拒绝缺失设备", False)
    except ValueError:
        check("严格模式拒绝缺失设备", True)

    auto = AcousticEngine()
    auto_imp = auto.import_library(feature_path, link_policy="auto_create")
    check("自动补建缺失设备", auto_imp["devices"] == 1 and auto.migration_link_status()["healthy"])

    mapped = AcousticEngine()
    mapped.add_device("TGT1", "目标泵")
    mapped.import_library(feature_path, link_policy="map", device_map={"SRC1": "TGT1"})
    check("ID 映射后特征关联目标设备",
          mapped.store.load_baseline("TGT1") is not None and len(mapped.events("TGT1")) >= 1)
    check("ID 映射不额外创建设备", len(mapped.store.devices()) == 1)

    ignored = AcousticEngine()
    ign_imp = ignored.import_library(feature_path, link_policy="ignore")
    check("忽略模式不产生孤儿特征",
          ign_imp["devices"] == 0 and ign_imp["baselines"] == 0 and
          ignored.migration_link_status()["healthy"])

    try:
        empty.import_device_library(feature_path)
        check("设备库导入拒绝特征库包", False)
    except ValueError:
        check("设备库导入拒绝特征库包", True)
    try:
        empty.import_library(device_path)
        check("特征库导入拒绝设备库包", False)
    except ValueError:
        check("特征库导入拒绝设备库包", True)

    orphan = AcousticEngine()
    orphan.store.save_baseline("ORPHAN1", "{}")
    orphan.store.add_event("ORPHAN1", "fault", 0.5)
    orphan.store.add_node("ORPHAN-NODE", "ORPHAN1", "X")
    st = orphan.migration_link_status()
    check("孤儿数据被识别", "ORPHAN1" in st["missing_device_ids"] and not st["healthy"])
    repaired = orphan.repair_links("create_devices")
    check("补建缺失设备修复断链", repaired["created"] == 1 and orphan.migration_link_status()["healthy"])
    orphan.store.save_baseline("ORPHAN2", "{}")
    orphan.store.add_event("ORPHAN2", "fault", 0.5)
    removed = orphan.repair_links("remove_orphans")
    check("删除孤儿特征修复断链", removed["removed"] >= 2 and orphan.migration_link_status()["healthy"])

    os.remove(device_path)
    os.remove(feature_path)


def test_device_identification():
    print("\n[噪声下设备身份识别]")
    eng = AcousticEngine()
    devices = ["PUMP-A", "FAN-B", "CNC-C"]
    for device_id in devices:
        eng.add_device(device_id, device_id)
        eng.enroll_device_fingerprint(device_id,
                                      [synth_device(device_id, seed=k) for k in range(6)])
    noise_labels = ["forklift", "rain", "voice", "horn", "crane"]
    for i, label in enumerate(noise_labels):
        eng.add_noise_sample(label, label, "测试位", synth_noise(label, 3.0, seed=200 + i), 16000)

    clean = eng.identify_device(synth_device("FAN-B", seed=999))
    check("干净环境识别设备", clean["identified"] and clean["device_id"] == "FAN-B")

    compensated = []
    for i, label in enumerate(noise_labels):
        mixed = mix_at_snr(synth_device("FAN-B", seed=123),
                           synth_noise(label, 3.0, seed=456 + i), 5.0)
        result = eng.identify_device(mixed)
        check(f"5dB {label} 干扰下仍识别设备", result["device_id"] == "FAN-B")
        compensated.append(result["noise_compensated"])
    check("环境噪音命中时启用特征域补偿", all(compensated))

    unknown = eng.identify_device(synth_noise("rain", 3.0, seed=777))
    check("非设备声音不误识别", not unknown["identified"])


def test_device_deletion():
    print("\n[设备删除]")
    eng = AcousticEngine()
    eng.add_device("DEL1", "删除测试设备")
    eng.enroll_baseline("DEL1", [synth_device("DEL1", seed=k) for k in range(3)])
    eng.register_node("DEL-NODE", "DEL1")
    eng.store.add_event("DEL1", "loaded", 0.8)
    check("删除前设备指纹存在", eng.store.load_device_profile("DEL1") is not None)
    check("删除设备成功", eng.delete_device("DEL1"))
    check("设备台账已清除", all(d["id"] != "DEL1" for d in eng.store.devices()))
    check("声纹基线已清除", eng.store.load_baseline("DEL1") is None)
    check("识别指纹已清除", eng.store.load_device_profile("DEL1") is None)
    check("事件与节点已清除",
          not eng.events("DEL1") and all(n["device_id"] != "DEL1" for n in eng.store.nodes()))
    check("重复删除返回未找到", not eng.delete_device("DEL1"))


def test_noise_library():
    print("\n[环境噪音库]")
    eng = AcousticEngine()
    labels = ["forklift", "rain", "voice", "horn", "crane"]
    for i, label in enumerate(labels):
        eng.add_noise_sample(label, label, "测试位", synth_noise(label, 3.0, seed=100 + i), 16000)
    check("环境噪音样本入库", len(eng.noise_samples()) == len(labels))
    check("环境噪音分类统计", eng.noise_stats()["total"] == len(labels))

    horn = eng.match_noise(synth_noise("horn", 3.0, seed=999))
    check("汽车喇叭命中噪音库", horn["is_noise"] and horn["label"] == "horn")
    for i, label in enumerate(labels):
        matched = eng.match_noise(synth_noise(label, 3.0, seed=500 + i))
        check(f"环境噪音可识别：{label}", matched["is_noise"] and matched["label"] == label)

    noisy = AcousticEngine()
    noisy.add_device("N1", "噪音测试设备")
    noisy.set_baseline("N1", [synth("loaded", seed=k) for k in range(5)])
    noisy.add_noise_sample("horn", "喇叭", "测试位", synth_noise("horn", 3.0, seed=1), 16000)
    result = noisy.check("N1", synth_noise("horn", 3.0, seed=2))
    check("环境噪声抑制误报", result.verdict == "环境噪声" and result.noise_label == "汽车喇叭")

    clean = AcousticEngine()
    clean.add_device("N2", "干净环境设备")
    clean.set_baseline("N2", [synth("loaded", seed=k) for k in range(5)])
    check("无噪音样本时故障判定不受影响",
          clean.check("N2", synth("fault", seed=8)).verdict == "异常")


def test_smoother():
    print("\n[状态平滑回归]")
    sm = StateSmoother()
    sm.smooth("loaded"); sm.smooth("loaded")
    check("稳态抖动被平滑(2:1多数)", sm.smooth("idle") == "loaded")
    sm2 = StateSmoother()
    check("故障态即时透传", sm2.smooth("idle") == "idle" and sm2.smooth("fault") == "fault")
    sm3 = StateSmoother()
    sm3.smooth("loaded")
    check("启停态即时透传", sm3.smooth("start_stop") == "start_stop")


def test_empty_input():
    print("\n[空输入边界]")
    s = Sampler()
    out = s.collect(np.array([], dtype=np.float32))
    check("空录音不抛异常", out.size == 0)


def test_feedback():
    print("\n[人工反馈闭环]")
    eng = AcousticEngine()
    eng.add_device("FB1", "反馈测试泵")
    eng.check("FB1", synth("fault", seed=42))
    ev = eng.events("FB1")[0]
    check("新事件默认待确认", ev["feedback"] == "pending")
    check("标记正常成功", eng.set_feedback(ev["id"], "normal"))
    check("反馈写入事件", eng.events("FB1")[0]["feedback"] == "normal")
    st = eng.feedback_stats()
    check("反馈统计正确", st["normal"] == 1 and st["total"] == 1)
    check("按反馈筛选报告", len(eng.reports(feedback="normal")) == 1)
    check("取消反馈回待确认", eng.set_feedback(ev["id"], "pending") and
          eng.events("FB1")[0]["feedback"] == "pending")
    try:
        eng.set_feedback(ev["id"], "invalid")
        check("非法反馈被拒绝", False)
    except ValueError:
        check("非法反馈被拒绝", True)


def test_features():
    print("\n[特征提取]")
    y = synth("loaded", seed=1)
    f = extract(y)
    check(f"轻量特征维度正确 ({len(f)})", len(f) == 3 + 16)
    check("特征值有限", bool(np.all(np.isfinite(f))))
    mel = log_mel_spectrogram(y)
    check(f"Log-Mel 频谱维度正确 {mel.shape}", mel.shape[0] > 0 and mel.shape[1] == 128)


def main():
    print("\n" + "#" * 60)
    print("# 核心引擎自动化测试")
    print("#" * 60)
    test_features()
    test_classifier()
    test_point_check()
    test_monitor()
    test_switch()
    test_migration()
    test_library_links()
    test_smoother()
    test_empty_input()
    test_feedback()
    test_noise_library()
    test_device_identification()
    test_device_deletion()
    print("\n" + "=" * 60)
    print(f" 结果: {PASS} 通过, {FAIL} 失败")
    print("=" * 60)
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
