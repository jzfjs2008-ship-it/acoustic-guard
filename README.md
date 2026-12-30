# 声纹巡检 · 工厂设备声纹检测

[![CI](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)
[![Flutter 3.35](https://img.shields.io/badge/Flutter-3.35-02569B.svg)](app)
[![Tests](https://img.shields.io/badge/tests-77%20passed-brightgreen.svg)](tests/test_core.py)
[![Offline](https://img.shields.io/badge/offline-first-orange.svg)](README.md)

通过采集工厂设备运行声音，自动识别 **空载 / 负载 / 启停 / 故障** 四态，支持 **点检** 与 **统一监听判断** 两种模式，记录开关机时间、抑制环境噪音误报，并在噪声下识别设备声学身份。**核心算法完全本地运行，不依赖网络服务，音频不上传。**

提供三种交付形态：

| 形态 | 说明 | 获取方式 |
|---|---|---|
| **Android App** | Flutter 离线实现，手机直接录音与判定 | [下载 APK](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/app-release.apk) |
| **Windows 桌面版** | 单文件 exe，内嵌 WebView2 窗口 | [下载 EXE](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/AcousticGuard-Windows.exe) |
| **Python 源码 / Web** | 核心引擎 + 可选 FastAPI 可视化界面 | 见下方「快速开始」 |

---

## 核心特性

- **四态识别**：轻量声学特征 + Log-Mel 频谱 + 状态平滑，判定空载 / 负载 / 启停 / 故障
- **点检模式**：针对单台设备录音建基线并判定当前状态
- **统一监听判断**：多节点采集、中心引擎融合与冲突消解
- **开关机记录**：基于能量包络与启停检测，稳态不误触发
- **环境噪音库**：叉车 / 下雨 / 人声 / 汽车喇叭 / 天车等分类录入，命中干扰时结论标记为「环境噪声」而非设备故障
- **噪声下设备识别**：谱减补偿 + 梅尔形状指纹 + Top-K 拒识
- **特征库迁移**：设备库与特征库独立导入导出，SHA-256 校验、幂等去重、孤儿特征检测与关联修复，支持设备 ID 映射
- **实时频谱可视化**：浏览器 Web Audio + Canvas 或 Flutter CustomPainter，分析全在本地完成
- **离线优先**：Android 端核心算法以 Dart 完整实现，断网可用；Python 端亦无需外部服务

---

## 架构

```mermaid
flowchart LR
    subgraph Input["声音采集"]
        MIC["麦克风 / 录音文件"]
    end

    subgraph Core["核心引擎（本地）"]
        AUDIO["预处理 · VAD · 分帧 · 启停"]
        FEAT["轻量特征 / Log-Mel / 基线"]
        CLS["四态分类器 + 状态平滑"]
        NOISE["环境噪音库 · 干扰抑制"]
        ID["设备声学身份识别"]
        STORE[("SQLite 本地存储")]
    end

    subgraph Clients["客户端"]
        APP["Android · Flutter / Dart"]
        DESK["Windows · WebView2 桌面版"]
        WEB["Web · FastAPI + 静态页"]
    end

    MIC --> AUDIO --> FEAT --> CLS
    FEAT --> NOISE
    FEAT --> ID
    NOISE --> CLS
    ID --> CLS
    CLS --> STORE
    APP -.-> Core
    DESK -.-> Core
    WEB -.-> Core
```

核心算法在 `core/`（Python）与 `app/lib/core/`（Dart）各有一套对齐实现，二者共享特征定义与分类器参数（`app/assets/classifier.json`）。

---

## 目录结构

```
.
├── README.md                  # 本文件
├── 使用说明书.md               # Windows 桌面版操作手册
├── 项目开发书.md               # 完整设计与开发文档 V3.0（16 章）
├── CONTRIBUTING.md            # 贡献指南
├── LICENSE                    # MIT
├── core/                      # 核心引擎（纯 Python，无 GUI 依赖）
│   ├── audio.py               # 采样：预处理 / VAD / 分帧 / 启停检测
│   ├── features.py            # 特征提取：轻量特征 / Log-Mel / 基线
│   ├── classifier.py          # 四态分类器 + 状态平滑
│   ├── storage.py             # SQLite 存储
│   ├── pointcheck.py          # 点检模式
│   ├── monitor.py             # 统一监听判断 + 中心判断引擎
│   ├── migration.py           # 设备库 / 特征库导出导入 + 关联校验
│   ├── noise.py               # 环境噪音样本库 + 干扰识别
│   ├── deviceid.py            # 噪声下设备声学身份识别
│   └── engine.py              # 统一引擎入口 AcousticEngine
├── app/                       # Flutter Android 离线应用
│   ├── lib/core/              # 与 Python 核心对齐的 Dart 离线实现
│   ├── lib/ui/                # 巡检 / 识别 / 实时 / 数据 四个页面
│   └── assets/classifier.json # 分类器参数
├── server/app.py              # 可选 FastAPI 服务（诊断 / 节点 / 事件 / 迁移）
├── web/                       # 声纹录入 / 数据迁移 / 实时频谱页面
├── tests/test_core.py         # 77 项自动化测试
├── 验证/                      # 可行性验证脚本与结果
├── cli_demo.py                # 端到端 CLI 演示
├── launcher.py                # 桌面版启动器（pywebview）
├── build.spec                 # PyInstaller 打包配置
└── requirements.txt           # Python 依赖
```

---

## 快速开始

### 1. 安装 Android APK

从 [Releases](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest) 下载 `app-release.apk` 传到手机，允许麦克风权限后即可使用。支持 Android 8.0+（minSdk 由 Flutter 默认配置决定），完全离线。

或使用源码构建：

```bash
cd app
flutter pub get
flutter analyze
flutter build apk --release
# 产物：app/build/app/outputs/flutter-apk/app-release.apk
```

> 若项目路径含中文字符，需保留 `app/android/gradle.properties` 中的 `android.overridePathCheck=true`。
> 使用 Flutter 3.35.5 / Dart 3.9.2 构建验证通过。

### 2. 运行 Python 核心引擎

```bash
pip install -r requirements.txt
python cli_demo.py             # 点检四态、多节点融合、开关机检测、特征库迁移演示
```

### 3. 启动本地 Web 界面

```bash
uvicorn server.app:app --reload --port 8000
```

| 地址 | 用途 |
|---|---|
| `http://127.0.0.1:8000/enroll` | 声纹录入：设备声纹 + 环境噪音双分区 |
| `http://127.0.0.1:8000/migration` | 设备库 / 特征库独立导入导出与关联修复 |
| `http://127.0.0.1:8000/spectrum` | 实时频谱曲线（Web Audio + Canvas，音频不上传） |
| `http://127.0.0.1:8000/docs` | FastAPI 接口文档 |

### 4. 构建 Windows 桌面版

```bash
pip install -r requirements.txt
pyinstaller build.spec          # 生成 dist/声纹巡检.exe
```

双击 exe 启动本地服务并弹出 WebView2 原生窗口，无需安装 Python。详见 [使用说明书.md](使用说明书.md)。

---

## 测试与验证

```bash
python tests/test_core.py                   # 77 项自动化测试
python 验证/feature_separability.py         # 四态可分性验证
python 验证/standalone_dualmode.py          # 双模 / 迁移综合验证
cd app && flutter analyze                   # Dart 静态分析
```

| 能力 | 实现 | 验证结果 |
|---|---|---|
| 四态识别（空载/负载/启停/故障） | `core/classifier.py` | 准确率 100% |
| 点检模式 | `core/pointcheck.py` | 4/4 状态正确 |
| 统一监听判断 | `core/monitor.py` | 多节点融合 100%，冲突消解 |
| 开关机记录 | `core/audio.py` 能量包络 | 启停检出、稳态不误触 |
| 设备库 / 特征库迁移 | `core/migration.py` | SHA-256 + 类型隔离 + 严格/映射/补建策略 |
| 环境噪音抑制 | `core/noise.py` | 五类噪音识别 + 点检/监听抑制误报 |
| 噪声下设备身份识别 | `core/deviceid.py` | 谱减补偿 + 梅尔形状指纹 + Top-K 拒识 |

> 上述指标基于合成信号与本地测试集；真实车间录音采集与阈值标定需在现场试点阶段完成。

---

## 文档

- [使用说明书.md](使用说明书.md) — Windows 桌面版界面与操作手册
- [项目开发书.md](项目开发书.md) — 需求、算法设计、数据模型与开发路线（V3.0，16 章）
- [app/README.md](app/README.md) — Flutter Android 客户端说明
- [CONTRIBUTING.md](CONTRIBUTING.md) — 贡献指南

## 开发路线

- **M1 点检版**：台账 + 采样 + 四态 + 基线 + 特征库导出（已实现）
- **M2 统一监听版**：多节点 + 集中判断 + 全局看板（已实现）
- **M3 移动端 / Web 增强**：Flutter 离线 Android App + Web 可视化（已实现）
- **M4 试点优化**：真实车间数据标定阈值（待现场试点）

## 许可

本项目以 [MIT License](LICENSE) 开源，可自由使用、修改与商用。欢迎 Issue、PR 与 Star。
