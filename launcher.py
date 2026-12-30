# -*- coding: utf-8 -*-
"""桌面启动入口：以原生 Windows 窗口承载 Web 界面。

PyInstaller 打包的主程序。双击 exe 后：
1. 选择一个可用端口（优先 8000，被占用则顺延）
2. 在后台线程运行 FastAPI 服务
3. 服务就绪后打开一个原生窗口（复用系统 WebView2，不弹出浏览器）
4. 关闭窗口即退出程序
"""
import os
import socket
import sys
import threading
import time
import traceback

import uvicorn
import webview


def _log_error(exc: BaseException):
    """窗口模式下没有控制台，把异常写入 exe 同级日志文件。"""
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.getcwd()
        with open(os.path.join(base, "error.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + traceback.format_exc() + "\n")
    except Exception:
        pass


def _find_free_port(preferred: int = 8000) -> int:
    """优先使用 preferred，被占用则从 8001 起寻找空闲端口。"""
    for port in range(preferred, preferred + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_ready(port: int, timeout: float = 15.0) -> bool:
    """轮询端口，确认服务已开始监听。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    port = _find_free_port(8000)
    url = f"http://127.0.0.1:{port}/spectrum"

    # 必须在导入 server.app 之前确定好工作目录语义（app 内按 __file__/frozen 解析）
    from server.app import app

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    # 后台线程运行服务；主线程由 pywebview 接管窗口消息循环
    threading.Thread(target=server.run, daemon=True).start()

    if not _wait_ready(port):
        print("服务启动失败，请检查端口或环境变量。")
        return

    print("=" * 56)
    print(" 工厂设备声纹检测 · 桌面版")
    print(f" 服务地址：http://127.0.0.1:{port}/")
    print(" 关闭窗口即可退出程序。")
    print("=" * 56)

    window = webview.create_window(
        "工厂设备声纹检测",
        url,
        width=1280,
        height=820,
        min_size=(900, 600),
        resizable=True,
    )
    # 窗口关闭后停止服务并退出
    def on_closed():
        server.should_exit = True

    window.events.closing += on_closed
    webview.start()


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        _log_error(exc)
        raise
