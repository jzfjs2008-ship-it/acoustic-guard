# 声纹巡检 · Android 客户端

Flutter 离线版移动端，核心算法全部以 Dart 实现，**无需连接电脑或云端服务**，录音与识别在手机本地完成。

## 功能

| 页面 | 说明 |
|---|---|
| 巡检 | 点检模式：选择设备、录音 3–5 秒，判定空载 / 负载 / 启停 / 故障四态并记录事件 |
| 识别 | 统一监听判断：设备声纹库与环境噪音库管理、噪声下设备身份识别、噪音误报抑制 |
| 实时 | 实时频谱曲线、历史峰值线与异常高频带高亮（CustomPainter 绘制） |
| 数据 | 设备库 / 特征库分别导出导入，含关联校验与修复 |

深浅色主题可切换，支持 Android 麦克风权限申请、SQLite 本地持久化。

## 构建

要求 Flutter 3.35.x（Dart 3.9.2）、JDK 21、Android SDK（Platform 34/36、NDK 27、CMake 3.22）。

```bash
flutter pub get
flutter analyze
flutter build apk --release
```

产物：`build/app/outputs/flutter-apk/app-release.apk`

> 若项目路径含中文字符，需在 `android/gradle.properties` 中保留 `android.overridePathCheck=true`。

## 架构

```
lib/
├── main.dart                  # 入口
├── core/                      # 纯 Dart 离线引擎（与根目录 core/ 算法对齐）
│   ├── audio.dart             # 采样 / VAD / 分帧
│   ├── dsp.dart               # FFT / 梅尔滤波 / 谱减
│   ├── features.dart          # Log-Mel 与轻量特征
│   ├── classifier.dart        # 四态分类 + 状态平滑
│   ├── classifier_constants.dart
│   ├── noise.dart             # 环境噪音库与干扰识别
│   ├── deviceid.dart          # 噪声下设备声学身份识别
│   ├── storage.dart           # SQLite 持久化
│   ├── offline_engine.dart    # 统一引擎入口
│   ├── recorder_service.dart  # 录音封装（record 插件）
│   ├── api_client.dart        # MethodChannel / EventChannel 封装
│   ├── engine_service.dart    # 业务服务层
│   ├── models.dart            # 数据模型
│   └── app_theme.dart         # 主题
└── ui/                        # 四个功能页与通用组件
```

预编译 APK 见仓库 [Releases](https://github.com/jzfjs2008-ship-it/acoustic-guard/releases)。
