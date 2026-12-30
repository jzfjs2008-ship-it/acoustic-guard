# 声纹巡检 · 工厂设备声纹检测

[![CI](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/jzfjs2008-ship-it/acoustic-guard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)
[![Flutter 3.35](https://img.shields.io/badge/Flutter-3.35-02569B.svg)](app)
[![Tests](https://img.shields.io/badge/tests-77%20passed-brightgreen.svg)](tests/test_core.py)

通过设备运行声音自动识别 **空载 / 负载 / 启停 / 故障**，支持点检与统一监听、环境噪音误报抑制、设备声学身份识别与特征库迁移。**核心算法完全本地离线运行，录音不上传。**

## 下载

| 形态 | 说明 | 链接 |
|---|---|---|
| Android App | Flutter 离线版，手机直接录音判定 | [app-release.apk](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/app-release.apk) |
| Windows 桌面版 | 单文件 exe，内嵌 WebView2 窗口 | [AcousticGuard-Windows.exe](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases/latest/download/AcousticGuard-Windows.exe) |

历史版本见 [Releases](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases)。

## 特性

- 四态识别（空载 / 负载 / 启停 / 故障）与开关机事件记录
- 点检模式 + 多节点统一监听判断
- 环境噪音库抑制误报、噪声下设备身份识别
- 设备库 / 特征库独立导入导出与关联修复
- 实时频谱可视化（Web Audio / Flutter CustomPainter）
- 离线优先，Android 端核心算法以 Dart 完整实现

## 快速开始

```bash
pip install -r requirements.txt
python cli_demo.py                 # 核心引擎演示
python tests/test_core.py          # 77 项自动化测试

uvicorn server.app:app --port 8000 # 本地 Web 界面：/enroll、/migration、/spectrum
```

构建 Android APK：

```bash
cd app
flutter pub get
flutter build apk --release
# 产物：app/build/app/outputs/flutter-apk/app-release.apk
```

构建 Windows 桌面版：`pyinstaller build.spec`

## 目录

```
core/       # Python 核心引擎
app/        # Flutter Android 离线应用
server/     # 可选 FastAPI 服务
web/        # 声纹录入 / 迁移 / 频谱页面
tests/      # 核心引擎测试
验证/       # 可行性验证脚本
```

## 测试

CI 在每次 Push / PR 自动运行 `python tests/test_core.py`（77 项通过）、`flutter analyze` 与 `flutter test`。

## 贡献与许可

欢迎 Issue 和 Pull Request，详见 [CONTRIBUTING.md](CONTRIBUTING.md)。本项目以 [MIT License](LICENSE) 开源。

> 定位为设备状态初筛参考，不替代专业检测仪器；真实车间阈值需在现场试点标定。
