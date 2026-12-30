# 声纹巡检 · 工厂设备声纹检测

[![CI](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)
[![Flutter 3.35](https://img.shields.io/badge/Flutter-3.35-02569B.svg)](app)
[![Tests](https://img.shields.io/badge/tests-77%20passed-brightgreen.svg)](tests/test_core.py)
[![Offline](https://img.shields.io/badge/offline--first-orange.svg)](README.md)

通过采集工厂设备运行声音，自动识别 **空载 / 负载 / 启停 / 故障** 四态，支持 **点检** 与 **统一监听判断** 两种模式，记录开关机时间、抑制环境噪音误报，并在噪声下识别设备声学身份。**核心算法完全本地运行，不依赖网络服务，录音不上传。**

> **定位说明**：本系统定位为设备状态**初筛参考**，不替代振动分析仪、红外热像仪等专业检测仪器；现场部署需结合实际设备标定阈值。

提供三种交付形态：

| 形态 | 说明 | 获取方式 |
|---|---|---|
| **Android App** | Flutter 离线实现，手机直接录音与判定 | [下载 APK](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/app-release.apk) |
| **Windows 桌面版** | 单文件 exe，内嵌 WebView2 原生窗口 | [下载 EXE](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/AcousticGuard-Windows.exe) |
| **Python 源码 / Web** | 核心引擎 + FastAPI 可视化界面 | 见下方「快速开始」 |

---

## 目录

- [核心特性](#核心特性)
- [架构与设计](#架构与设计)
- [快速开始](#快速开始)
- [使用指南](#使用指南)
- [数据迁移](#数据迁移)
- [测试与验证](#测试与验证)
- [开发与贡献](#开发与贡献)
- [许可](#许可)

---

## 核心特性

- **四态识别**：轻量声学特征（19 维）+ Log-Mel 频谱 + 状态平滑，判定空载 / 负载 / 启停 / 故障
- **点检模式**：人持手机到设备旁录 3–10 秒，端侧即时判定并比对健康基线
- **统一监听判断**：多节点固定部署、持续采样，中心引擎时间对齐、多源加权融合与冲突消解（可纯本地）
- **开关机记录**：基于能量包络上升沿 / 下降沿与状态机，稳态不误触发
- **环境噪音库**：叉车 / 下雨 / 人声 / 汽车喇叭 / 天车等分类录入，命中干扰时结论标记为「环境噪声」而非设备故障
- **噪声下设备识别**：谱减补偿 + 梅尔形状指纹 + Top-K 拒识
- **特征库迁移**：设备库与特征库独立导入导出，SHA-256 校验、幂等去重、孤儿特征检测与关联修复，支持设备 ID 映射
- **实时频谱可视化**：浏览器 Web Audio + Canvas 或 Flutter CustomPainter，分析全在本地完成
- **离线优先**：Android 端核心算法以 Dart 完整实现，断网可用；Python 端亦无需外部服务

### 设计原则

1. **离线优先**：核心能力全部端侧完成，网络请求次数为 0
2. **数据可迁移**：特征库标准化导出 / 导入，避免数据锁定
3. **可解释**：输出状态、置信度、相似度与证据
4. **保守声明**：仅作初筛与异常复核，异常结论需现场人工确认

---

## 架构与设计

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

### 四态声学判据

| 状态 | 声学特征 | 价值 |
|---|---|---|
| 空载（`idle`） | RMS 低且稳定、谐波规律、无冲击 | 发现空转 |
| 负载（`loaded`） | RMS 高、谐波丰富、基频略升 | 核算产能 |
| 启停（`start_stop`） | 能量包络斜坡、瞬态冲击 | 记录开关机 |
| 故障（`fault`） | 周期冲击、高频摩擦、频谱通量异常 | 早期预警 |

音频前端：16 kHz 单声道、25 ms 帧长 / 10 ms 帧移、高通 80 Hz、谱减降噪、削波检测。启停用 100–200 ms 短窗，稳态用 1–3 s 窗；故障采用「偏离基线 + 冲击」双判据，且故障 / 启停态在状态平滑中即时透传。

### 双模工作体系

| 维度 | 点检模式 | 统一监听判断模式 |
|---|---|---|
| 触发 | 人主动 | 系统持续自动 |
| 覆盖 | 单设备近距离 | 多节点区域覆盖 |
| 部署 | 手持手机 | 手机固定插电为节点 |
| 判断 | 端侧即时 | 节点初判 + 中心集中判断（可纯本地） |
| 用途 | 精准诊断、建立基线、异常复核 | 四态时间表、开关机、全局异常 |

两模式共享采样、特征、四态模型、特征库与事件库；点检建立的基线供监听使用，监听报警后可回到点检复核并回填反馈。中心判断引擎流程：时间对齐 → 设备归属 → 多源置信度加权融合 → 冲突消解（低一致度标记待复核）→ 状态平滑 → 全局状态表。

### 目录结构

```
.
├── README.md                  # 本文件（唯一文档）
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
├── app/test/core_test.dart    # Dart 核心单元测试
├── 验证/                      # 可行性验证脚本与结果
├── cli_demo.py                # 端到端 CLI 演示
├── launcher.py                # 桌面版启动器（pywebview）
├── build.spec                 # PyInstaller 打包配置
└── requirements.txt           # Python 依赖
```

---

## 快速开始

### 1. 安装 Android APK

从 [Releases](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest) 下载 `app-release.apk` 传到手机，允许麦克风权限后即可使用，完全离线。App 底部四个页签：

| 页签 | 用途 |
|---|---|
| 巡检 | 点检模式：选设备、录音 3–5 秒，判定四态并记录事件 |
| 识别 | 设备声纹库与环境噪音库管理、噪声下设备身份识别、误报抑制 |
| 实时 | 实时频谱曲线、历史峰值线与异常高频带高亮 |
| 数据 | 设备库 / 特征库分别导出导入，含关联校验与修复 |

支持深浅色主题切换，数据保存在手机本地 SQLite。

源码构建：

```bash
cd app
flutter pub get
flutter analyze --no-fatal-infos
flutter test
flutter build apk --release
# 产物：app/build/app/outputs/flutter-apk/app-release.apk
```

> 若项目路径含中文字符，需保留 `app/android/gradle.properties` 中的 `android.overridePathCheck=true`。
> 使用 Flutter 3.35.5 / Dart 3.9.2、JDK 21、Android SDK（Platform 34/36、NDK 27、CMake 3.22）构建验证通过。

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

### 4. 构建 / 运行 Windows 桌面版

```bash
pip install -r requirements.txt
pyinstaller build.spec          # 生成 dist/声纹巡检.exe
```

双击 exe 启动本地服务并弹出标题为「工厂设备声纹检测」的 WebView2 原生窗口，不打开系统浏览器；关闭窗口即退出。端口优先 8000，被占用自动顺延（8001、8002……）。首次启动单文件 exe 需十几秒解压；系统需安装 Microsoft Edge WebView2 Runtime。

---

## 使用指南

### 声纹录入（设备声纹 / 环境噪音）

Web / 桌面版顶部导航进入「声纹录入」，可切换两个分区：

**设备声纹**
1. **添加设备**：填写设备 ID（唯一标识，如 `PUMP-001`）、名称、类型（水泵/风机/电机/压缩机/机床/其他）、位置。
2. **录入声纹**：选择设备与状态（负载/空载），授权麦克风后延迟约 0.5 秒开始录 3–5 秒正常运行声音（最长 10 秒自动停止）；无麦克风可用「演示录入」合成信号。录音保存在 `data/recordings/`。
3. **设备清单**：汇总设备总数、已录声纹数、故障设备数；表格展示声纹状态、当前四态、置信度、事件数与更新时间；支持 `↑`/`↓` 调整顺序与删除设备（连带清除声纹、事件、节点与识别指纹）。

**环境噪音**
1. **分类入库**：选择叉车、下雨、人声、汽车喇叭、天车或其他，录 3–10 秒（有 0.5 秒延迟避开点击声），支持 3/5/8/10 秒时长。
2. **样本清单**：按类别筛选、WAV 回放、查看时长与 RMS、删除；保存在 `data/recordings/noise/`。
3. **演示与匹配验证**：一键生成合成噪音；「录制并匹配」不保存，只与噪音库比对，显示命中类别与置信度。命中时点检 / 监听结论标记为「环境噪声」，不再误报设备故障。

### 实时识别（频谱可视化）

纯环境声音可视化，不绑定设备、不改变任何设备状态，所有分析在浏览器 / 手机本地完成：

- **开始**：授权麦克风实时显示频率—分贝曲线。
- **↻ 重新开始**：清零历史最高线并重画，短暂跳过采样以避开点击声。
- **■ 停止**：结束采集。

| 图例 | 含义 |
|---|---|
| 蓝色曲线 | 当前实时频谱，最高点标注对应频率 |
| 粉色曲线 | 从开始到现在每个频率点出现过的最高 dB |
| 橙色区域 | 异常高频带 |

下方「实时设备清单」只读展示设备信息，可手动刷新。

### 数据存储

所有数据保存在本地：

- Web / 桌面版：exe 或项目同级的 `data/`
  - `acoustic_server.db`：设备台账、声纹基线、事件、分类器、噪音样本索引
  - `recordings/`：设备声纹原始录音（WAV）
  - `recordings/noise/`：环境噪音样本原始录音（WAV）
- Android：应用私有目录的 SQLite 数据库

复制整个 `data/` 目录即可整体备份；删除后程序下次启动自动重建空库。

### 常见问题

**Q：桌面版窗口没有弹出？**
A：确认系统已安装 Microsoft Edge WebView2 Runtime；首次启动需等待十几秒解压。若仍无窗口，检查是否有安全软件拦截。

**Q：提示端口被占用？**
A：程序会自动顺延使用下一个端口，无需手动处理。

**Q：点了录音没反应？**
A：检查麦克风权限（浏览器地址栏左侧锁形图标或系统设置），并确认麦克风未被其他程序独占。

**Q：设备没有录入声音却显示运行？**
A：「实时识别」仅展示环境声音，不会记为某台设备的运行状态；设备状态以「声纹录入」页或「巡检」页的设备清单为准。

---

## 数据迁移

用于设备库与特征库的备份、迁移与恢复，两类文件严格隔离：

| 库 | 文件内容 |
|---|---|
| 设备库 `acoustic_device_library.json` | 设备台账与监听节点，**不含**基线、事件、分类器 |
| 特征库 `acoustic_feature_library.json` | 基线、Embedding、分类器、事件与设备关联快照，**不含**原始音频 |

- **导出**：单个 JSON 文件，带 SHA-256 校验和，可验证完整性。
- **导入**：拖拽文件到对应上传区，冲突策略可选 **合并**（保留已有信息 / 保留双方、事件去重）/ **覆盖** / **跳过**。
- **设备关联策略**（导入特征库时）：自动补建缺失设备（兼容性最好）/ 严格校验（设备库须已有对应设备）/ 映射模式（填写设备 ID 映射，如 `{"OLD_DEVICE_1":"NEW_DEVICE_1"}`）/ 忽略孤儿。
- **关联校验与修复**：展示缺失设备、孤儿基线 / 事件 / 节点，支持一键补建缺失设备或删除孤儿特征；重复导入按 `import_key` 幂等去重，文件类型不匹配、损坏文件或非法策略返回 400。

> 推荐顺序：先导出 / 导入设备库，再导出 / 导入特征库；设备 ID 变化时填写映射 JSON。

---

## 测试与验证

```bash
python tests/test_core.py                   # 77 项自动化测试
python 验证/feature_separability.py         # 四态可分性验证
python 验证/standalone_dualmode.py          # 双模 / 迁移综合验证
cd app && flutter analyze --no-fatal-infos && flutter test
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

### 路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| M0 调研验证 | 四态、离线、双模、迁移可行性 | 已完成 |
| M1 点检版 | 台账 + 采样 + 四态 + 基线 + 特征库导出 | 已完成 |
| M2 统一监听版 | 多节点 + 集中判断 + 全局看板 | 已完成 |
| M3 移动端 / Web 增强 | Flutter 离线 Android App + Web 可视化 | 已完成 |
| M4 试点优化 | 真实车间数据标定阈值、误报调优 | 待现场试点 |

---

## 开发与贡献

欢迎提交 Issue 和 Pull Request，详见 [CONTRIBUTING.md](CONTRIBUTING.md)。提交前请确认：

```bash
pip install -r requirements.txt
python tests/test_core.py
cd app && flutter pub get && flutter analyze --no-fatal-infos && flutter test
```

CI 在每次 Push / PR 时自动执行上述检查。请勿上传含敏感信息的真实设备原始录音；合成或脱敏样本即可。

---

## 许可

本项目以 [MIT License](LICENSE) 开源，可自由使用、修改与商用。欢迎 Issue、PR 与 Star。
