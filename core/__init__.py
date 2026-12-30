"""工厂设备声纹检测核心引擎 - 完全离线可用，不依赖大模型。"""

__version__ = "1.0.0"

from . import audio, features, classifier, storage, pointcheck, monitor, migration, engine

__all__ = [
    "audio", "features", "classifier", "storage",
    "pointcheck", "monitor", "migration", "engine",
]
