# Contributing / 贡献指南

欢迎提交 Issue 和 Pull Request。本项目完全开放，遵循 MIT 许可。

## 开始之前

- 请先在 [Issues](../../issues) 中搜索是否已存在相同问题。
- 涉及真实工厂设备的录音样本，请**不要**上传含敏感信息的原始音频；合成信号或脱敏样本即可。

## 开发环境

| 组件 | 版本要求 |
|---|---|
| Python | 3.10+ |
| Flutter | 3.35.x（Dart 3.9.2） |
| Android SDK | Platform 34/36、NDK 27、CMake 3.22（构建 APK 时自动安装） |

```bash
pip install -r requirements.txt
python tests/test_core.py          # 核心引擎测试
cd app && flutter pub get && flutter analyze
```

## 提交规范

- 提交前确保 `python tests/test_core.py` 全部通过，且 `flutter analyze` 无 error / warning。
- PR 请简要描述改动动机、影响模块与验证结果。
- 涉及阈值、特征或分类器参数调整时，请附上验证数据（可运行 `验证/` 下脚本）。

## 目录约定

- `core/` — 纯 Python 核心算法与存储，保持无 GUI 依赖
- `server/` + `web/` — 可选的本地 Web 可视化与 API
- `app/lib/core/` — 与 `core/` 对齐的 Dart 离线实现
- `app/lib/ui/` — Flutter 界面层

## 许可

提交即表示同意你的贡献以 MIT 许可发布。
