"""Web 服务（FastAPI）：界面、API 与多端状态汇聚。

启动: uvicorn server.app:app --reload --port 8000
文档: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time

import numpy as np
from fastapi import FastAPI, HTTPException, UploadFile, File, Request, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.audio import STATES, synth, synth_noise, synth_device, mix_at_snr
from core.engine import AcousticEngine

app = FastAPI(title="声纹巡检 Web 服务", version="1.0.0")


@app.middleware("http")
async def _local_origin_guard(request: Request, call_next):
    """拒绝来自外部站点的跨站写请求，缓解本地 CSRF。"""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlparse
            host = (urlparse(origin).hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=403, content={"detail": "拒绝跨站请求"})
    return await call_next(request)


# 运行目录：开发态为项目根，PyInstaller 打包态为 exe 所在目录（数据可持久化）
def _runtime_base() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_BASE_DIR = _runtime_base()

# 资源目录：打包后 web 页面位于 _MEIPASS 内（只读）
if getattr(sys, "frozen", False):
    _WEB_DIR = os.path.join(getattr(sys, "_MEIPASS", _BASE_DIR), "web")
else:
    _WEB_DIR = os.path.join(_BASE_DIR, "web")

# 挂载实时识别可视化页面（浏览器端动态可视化，音频不上传）
app.mount("/static", StaticFiles(directory=_WEB_DIR), name="static")


@app.get("/")
@app.get("/spectrum")
def spectrum_page():
    """实时识别可视化界面：麦克风或合成信号的动态频谱/波形/四态判定。"""
    return FileResponse(os.path.join(_WEB_DIR, "spectrum.html"))


@app.get("/enroll")
def enroll_page():
    """声纹录入界面：设备声纹录入 + 环境噪音录入。"""
    return FileResponse(os.path.join(_WEB_DIR, "enroll.html"))

# 全局引擎实例（演示用；生产应接数据库与鉴权）
_DATA_DIR = os.path.join(_BASE_DIR, "data")
os.makedirs(_DATA_DIR, exist_ok=True)
_engine = AcousticEngine(db_path=os.path.join(_DATA_DIR, "acoustic_server.db"))

# 浏览器频谱页上报的实时状态（内存态，超过 15 秒视为离线）
_LIVE_STATES: dict[str, dict] = {}
_LIVE_LOCK = threading.Lock()
_LIVE_TTL = 15.0


class LiveStateIn(BaseModel):
    device_id: str
    state: str
    confidence: float = 0.0
    source: str = "spectrum"


class DeviceIn(BaseModel):
    id: str
    name: str = ""
    type: str = ""
    location: str = ""


class DeviceReorderIn(BaseModel):
    """设备重排：按给定 ID 顺序排列。"""
    ids: list[str]


class NodeIn(BaseModel):
    id: str
    device_id: str
    area: str = ""


class EventIn(BaseModel):
    device_id: str
    state: str
    confidence: float = 0.0
    source: str = "monitor"
    node_id: str = ""


class FeedbackIn(BaseModel):
    verdict: str          # normal / abnormal / pending
    note: str = ""


class EnrollIn(BaseModel):
    """声纹录入：浏览器采集的 PCM 采样值（float32，16kHz）。"""
    device_id: str
    samples: list[float]
    sample_rate: int = Field(default=16000, ge=8000, le=192000)
    state: str = "loaded"   # 录入时设备状态：loaded/idle


class NoiseIn(BaseModel):
    """环境噪音录入：浏览器采集的 PCM 采样值（float32）。"""
    label: str
    name: str = ""
    location: str = ""
    samples: list[float]
    sample_rate: int = Field(default=16000, ge=8000, le=192000)


class NoiseMatchIn(BaseModel):
    """环境噪音匹配测试。"""
    samples: list[float]
    sample_rate: int = Field(default=16000, ge=8000, le=192000)
    threshold: float = Field(default=0.72, gt=0, le=1)


class DeviceIdEnrollIn(BaseModel):
    """演示设备声纹录入。"""
    device_ids: list[str]


class DeviceIdIdentifyIn(BaseModel):
    """噪声下设备身份识别。"""
    samples: list[float]
    sample_rate: int = Field(default=16000, ge=8000, le=192000)
    top_k: int = Field(default=3, ge=1, le=50)
    threshold: float = Field(default=0.62, gt=0, le=1)


class DeviceIdDemoIn(BaseModel):
    """一键演示：设备音 + 环境噪音混合识别。"""
    device_id: str
    noise_label: str = "forklift"
    snr_db: float = Field(default=5.0, ge=-10, le=40)


# 声纹录音文件存储目录（保留原始录音以便追溯）
_REC_DIR = os.path.join(_BASE_DIR, "data", "recordings")
_NOISE_DIR = os.path.join(_REC_DIR, "noise")
os.makedirs(_REC_DIR, exist_ok=True)
os.makedirs(_NOISE_DIR, exist_ok=True)

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SAFE_RATE = (8000, 192000)
_MAX_UPLOAD = 32 * 1024 * 1024  # 32 MB


def _safe_stem(value: str, fallback: str = "item") -> str:
    """把任意字符串净化为可作文件名的安全片段，拒绝路径分隔与 ..。"""
    if not _SAFE_ID.match(value or "") or ".." in value:
        raise HTTPException(400, f"非法标识：{value!r}（仅允许字母数字 _ . -，长度 1-64）")
    return value


def _contained_path(path: str, root: str) -> str | None:
    """返回位于 root 内的绝对路径，否则返回 None，防止路径逃逸。"""
    full = os.path.abspath(path)
    base = os.path.abspath(root)
    try:
        return full if os.path.commonpath([full, base]) == base else None
    except ValueError:
        return None


def _check_rate(rate: int):
    if not _SAFE_RATE[0] <= rate <= _SAFE_RATE[1]:
        raise HTTPException(400, f"sample_rate 必须在 {_SAFE_RATE[0]}~{_SAFE_RATE[1]} 之间")


def _save_recording(device_id: str, samples: list[float], sample_rate: int) -> str:
    """用标准库 wave 保存录音为 WAV（设备 ID 经白名单净化）。"""
    import wave
    safe = _safe_stem(device_id, "device")
    path = os.path.join(_REC_DIR, f"{safe}_{int(time.time()*1000)}_{os.getpid()}.wav")
    if _contained_path(path, _REC_DIR) is None:
        raise HTTPException(400, "录音路径非法")
    pcm = np.clip(np.asarray(samples, dtype=np.float32), -1, 1)
    int16 = (pcm * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(int16.tobytes())
    return path


def _resample_to_16k(samples: list[float], sample_rate: int) -> np.ndarray:
    audio = np.asarray(samples, dtype=np.float32)
    if sample_rate == 16000 or audio.size == 0:
        return audio
    n = max(1, int(len(audio) * 16000 / sample_rate))
    return np.interp(np.linspace(0, len(audio) - 1, n),
                     np.arange(len(audio)), audio).astype(np.float32)


def _save_noise_recording(label: str, samples: list[float], sample_rate: int) -> str:
    """保存环境噪音原始录音，便于回放与复核。"""
    import wave
    safe_label = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)
    path = os.path.join(_NOISE_DIR, f"{safe_label}_{int(time.time()*1000)}_{os.getpid()}.wav")
    if _contained_path(path, _NOISE_DIR) is None:
        raise HTTPException(400, "录音路径非法")
    pcm = np.clip(np.asarray(samples, dtype=np.float32), -1, 1)
    int16 = (pcm * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(int16.tobytes())
    return path


@app.get("/health")
def health():
    return {"status": "ok", "engine": "offline-capable", "version": "1.0.0"}


@app.get("/api/devices")
def list_devices():
    return _engine.store.devices()


@app.post("/api/devices")
def add_device(d: DeviceIn):
    _engine.add_device(d.id, d.name, d.type, d.location)
    return {"ok": True, "id": d.id}


@app.post("/api/devices/reorder")
def reorder_devices(body: DeviceReorderIn):
    """按给定顺序重排设备清单。"""
    order = _engine.store.reorder_devices(body.ids)
    return {"ok": True, "ids": order}


@app.delete("/api/devices/{device_id}")
def delete_device(device_id: str):
    """删除设备及其声纹、事件、节点、识别指纹和原始录音。"""
    existed = _engine.delete_device(device_id)
    if not existed:
        raise HTTPException(404, "设备不存在")
    with _LIVE_LOCK:
        _LIVE_STATES.pop(device_id, None)
    # 清理该设备的原始 WAV 录音（目录项名匹配，不接受路径分隔符）
    prefix = device_id + "_" if not any(ch in device_id for ch in ("/", "\\", "..")) else ""
    if prefix:
        try:
            for name in os.listdir(_REC_DIR):
                if name.startswith(prefix) and name.lower().endswith(".wav"):
                    full = _contained_path(os.path.join(_REC_DIR, name), _REC_DIR)
                    if full and os.path.isfile(full):
                        os.remove(full)
        except OSError:
            pass
    return {"ok": True, "id": device_id}


@app.post("/api/live-state")
def report_live_state(s: LiveStateIn):
    """浏览器频谱页上报当前设备的实时状态，供设备管理页展示。"""
    if s.state not in STATES:
        raise HTTPException(400, f"state 必须是 {','.join(STATES)}")
    if not any(d["id"] == s.device_id for d in _engine.store.devices()):
        raise HTTPException(404, "设备不存在")
    with _LIVE_LOCK:
        _LIVE_STATES[s.device_id] = {
            "state": s.state,
            "confidence": round(max(0.0, min(1.0, s.confidence)), 3),
            "source": s.source,
            "ts": time.time(),
        }
    return {"ok": True, "device_id": s.device_id}


@app.get("/api/devices/status")
def device_status():
    """设备运行状况清单：核心引擎状态 + 浏览器实时上报状态。"""
    result = _engine.device_status()
    now = time.time()
    with _LIVE_LOCK:
        for item in result:
            item["running"] = False
            live = _LIVE_STATES.get(item["id"])
            if not live:
                continue
            if now - live["ts"] > _LIVE_TTL:
                _LIVE_STATES.pop(item["id"], None)
                continue
            item["running"] = True
            item["state"] = live["state"]
            item["state_label"] = {"idle": "空载", "loaded": "负载",
                                   "start_stop": "启停", "fault": "故障"}[live["state"]]
            item["confidence"] = live["confidence"]
            item["last_seen"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(live["ts"]))
            item["live_source"] = live["source"]
    return result


@app.post("/api/devices/enroll")
def enroll_baseline(e: EnrollIn):
    """声纹录入：接收浏览器采样的 PCM，保存录音并建立该设备声纹基线。"""
    if e.state not in ("loaded", "idle"):
        raise HTTPException(400, "state 必须是 loaded 或 idle")
    if not any(d["id"] == e.device_id for d in _engine.store.devices()):
        raise HTTPException(404, "设备不存在")
    if len(e.samples) < e.sample_rate:  # 至少 1 秒
        raise HTTPException(400, "录音太短，至少 1 秒")
    # 重采样到 16kHz（核心引擎统一采样率）
    audio = np.asarray(e.samples, dtype=np.float32)
    if not np.all(np.isfinite(audio)):
        raise HTTPException(400, "采样值包含非法数值")
    if e.sample_rate != 16000:
        n = max(1, int(len(audio) * 16000 / e.sample_rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n),
                          np.arange(len(audio)), audio).astype(np.float32)
    path = _save_recording(e.device_id, audio.tolist(), 16000)
    result = _engine.enroll_baseline(e.device_id, [audio])
    return {**result, "recording_path": path, "duration_s": round(len(audio)/16000, 2),
            "state_at_enroll": e.state}


@app.post("/api/devices/enroll-demo")
def enroll_demo(device_id: str, state: str = "loaded"):
    """无麦克风时的演示录入：用合成信号建立基线。"""
    if state not in ("idle", "loaded"):
        state = "loaded"
    if not any(d["id"] == device_id for d in _engine.store.devices()):
        raise HTTPException(404, "设备不存在")
    samples = [synth(state, seed=100 + k) for k in range(8)]
    path = _save_recording(device_id, samples[0].tolist(), 16000)
    result = _engine.enroll_baseline(device_id, samples)
    return {**result, "recording_path": path, "state_at_enroll": state, "demo": True}


@app.post("/api/nodes")
def add_node(n: NodeIn):
    _engine.register_node(n.id, n.device_id, n.area)
    return {"ok": True, "id": n.id}


@app.get("/api/nodes")
def list_nodes():
    return _engine.store.nodes()


@app.post("/api/state-events")
def add_event(e: EventIn):
    _engine.store.add_event(e.device_id, e.state, e.confidence, e.source, e.node_id)
    return {"ok": True}


@app.get("/api/state-events")
def list_events(device_id: str | None = None, limit: int = Query(100, ge=1, le=100000)):
    return _engine.events(device_id, limit)


@app.get("/api/unified-state")
def unified_state():
    return _engine.global_state()


@app.get("/migration")
def migration_page():
    """迁移界面：设备库/特征库独立导出导入、关联状态与断链修复。"""
    return FileResponse(os.path.join(_WEB_DIR, "migration.html"))


@app.post("/api/events/{event_id}/feedback")
def set_feedback(event_id: int, f: FeedbackIn):
    """人工反馈诊断结果（标记正常/异常）。"""
    try:
        ok = _engine.set_feedback(event_id, f.verdict, f.note)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(404, "事件不存在")
    return {"ok": True, "event_id": event_id, "verdict": f.verdict}


@app.get("/api/reports/list")
def list_reports(feedback: str | None = None, device_id: str | None = None,
                 limit: int = Query(200, ge=1, le=100000)):
    """诊断报告列表（支持按反馈状态/设备筛选）。"""
    return _engine.reports(feedback, device_id, limit)


@app.get("/api/reports/stats")
def report_stats():
    """反馈统计：待确认/正常/异常。"""
    return _engine.feedback_stats()


# ---- 环境噪音库 ----
@app.get("/api/noise/labels")
def noise_labels():
    return _engine.noise_labels()


@app.post("/api/noise/samples")
def add_noise_sample(n: NoiseIn):
    """录入环境噪音样本：保存 WAV 并提取特征指纹。"""
    if len(n.samples) < n.sample_rate:
        raise HTTPException(400, "录音太短，至少 1 秒")
    if not np.all(np.isfinite(np.asarray(n.samples, dtype=np.float32))):
        raise HTTPException(400, "采样值包含非法数值")
    audio = _resample_to_16k(n.samples, n.sample_rate)
    path = _save_noise_recording(n.label, audio.tolist(), 16000)
    try:
        return _engine.add_noise_sample(n.label, n.name, n.location, audio, 16000, path)
    except ValueError as e:
        if os.path.exists(path):
            os.remove(path)
        raise HTTPException(400, str(e))


@app.post("/api/noise/demo")
def demo_noise_sample(label: str, name: str = "", location: str = "演示样本"):
    """无麦克风时生成合成环境噪音样本，便于快速验证流程。"""
    audio = synth_noise(label, duration=3.0, seed=int(time.time() * 1000) % 10000)
    path = _save_noise_recording(label, audio.tolist(), 16000)
    try:
        return _engine.add_noise_sample(label, name, location, audio, 16000, path)
    except ValueError as e:
        if os.path.exists(path):
            os.remove(path)
        raise HTTPException(400, str(e))


@app.get("/api/noise/samples")
def list_noise_samples(label: str | None = None, limit: int = Query(200, ge=1, le=100000)):
    return _engine.noise_samples(label, limit)


@app.get("/api/noise/stats")
def noise_stats():
    return _engine.noise_stats()


@app.post("/api/noise/match")
def match_noise(n: NoiseMatchIn):
    """匹配环境噪音库，用于验证现场干扰是否会被识别并抑制误报。"""
    if not 0 < n.threshold <= 1:
        raise HTTPException(400, "threshold 必须在 0~1 之间")
    return _engine.match_noise(n.samples, n.sample_rate, n.threshold)


@app.delete("/api/noise/samples/{sample_id}")
def delete_noise_sample(sample_id: int):
    row = _engine.delete_noise_sample(sample_id)
    if not row:
        raise HTTPException(404, "样本不存在")
    path = row.get("path") or ""
    if path:
        full = os.path.abspath(path)
        root = os.path.abspath(_NOISE_DIR)
        try:
            inside = os.path.commonpath([full, root]) == root
        except ValueError:
            inside = False
        if inside and os.path.exists(full):
            os.remove(full)
    return {"ok": True, "id": sample_id}


@app.get("/api/noise/samples/{sample_id}/audio")
def noise_sample_audio(sample_id: int):
    row = _engine.store.noise_sample_by_id(sample_id)
    if not row or not row.get("path"):
        raise HTTPException(404, "录音文件不存在")
    full = _contained_path(row["path"], _NOISE_DIR)
    if not full or not os.path.exists(full):
        raise HTTPException(404, "录音文件不存在或路径非法")
    return FileResponse(full, media_type="audio/wav",
                        filename=os.path.basename(full))


# ---- 噪声下设备身份识别 ----
@app.get("/api/device-id/devices")
def device_id_devices():
    return _engine.device_status()


@app.post("/api/device-id/demo-enroll")
def demo_enroll_devices(body: DeviceIdEnrollIn):
    """用设备专属合成声纹建立识别模板，便于无现场数据时演示。"""
    if not body.device_ids:
        raise HTTPException(400, "device_ids 不能为空")
    created = []
    for device_id in body.device_ids:
        device_id = device_id.strip()
        if not device_id:
            continue
        _engine.add_device(device_id, device_id)
        samples = [synth_device(device_id, "loaded", 3.0, seed=k) for k in range(6)]
        _engine.enroll_device_fingerprint(device_id, samples)
        created.append(device_id)
    return {"ok": True, "devices": created}


@app.post("/api/device-id/identify")
def identify_device(body: DeviceIdIdentifyIn):
    if not 0 < body.threshold <= 1:
        raise HTTPException(400, "threshold 必须在 0~1 之间")
    return _engine.identify_device(body.samples, body.sample_rate,
                                   body.top_k, body.threshold)


@app.post("/api/device-id/demo-identify")
def demo_identify_device(body: DeviceIdDemoIn):
    """生成目标设备声音与环境噪音的混音，验证抗噪识别效果。"""
    if body.noise_label not in {item["value"] for item in _engine.noise_labels()}:
        raise HTTPException(400, f"未知噪音类别: {body.noise_label}")
    if body.device_id not in {d["id"] for d in _engine.store.devices()}:
        raise HTTPException(404, "设备不存在，请先录入设备声纹")
    existing = [s["label"] for s in _engine.noise_samples(limit=1000)]
    noise = synth_noise(body.noise_label, 3.0, seed=321)
    if body.noise_label not in existing:
        _engine.add_noise_sample(body.noise_label, "演示噪音", "演示环境", noise, 16000)
    target = synth_device(body.device_id, "loaded", 3.0, seed=654)
    mixed = mix_at_snr(target, noise, body.snr_db)
    result = _engine.identify_device(mixed)
    result["expected_device_id"] = body.device_id
    result["expected_device_name"] = body.device_id
    result["snr_db"] = body.snr_db
    result["correct"] = result["device_id"] == body.device_id
    return result


def _parse_device_map(raw: str) -> dict:
    """解析迁移用的设备 ID 映射（JSON 对象）。"""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        raise HTTPException(400, "device_map 必须是 JSON 对象，例如 {\"OLD1\":\"NEW1\"}")
    if not isinstance(parsed, dict):
        raise HTTPException(400, "device_map 必须是 JSON 对象，例如 {\"OLD1\":\"NEW1\"}")
    return {str(k): str(v) for k, v in parsed.items() if k and v}


def _download_json(path: str, filename: str, result) -> Response:
    with open(path, "rb") as f:
        content = f.read()
    return Response(
        content=content,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Checksum": result.checksum,
            "X-Item-Count": str(result.item_count),
        },
    )


def _unique_tmp(suffix: str) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix, dir=tempfile.gettempdir())
    os.close(fd)
    return path


def _read_upload_limited(upload: UploadFile) -> bytes:
    data = upload.file.read(_MAX_UPLOAD + 1)
    if not data:
        raise HTTPException(400, "上传文件为空")
    if len(data) > _MAX_UPLOAD:
        raise HTTPException(413, f"文件过大，上限 {_MAX_UPLOAD // (1024*1024)} MB")
    return data


@app.get("/api/device-library/export")
def export_device_library():
    """导出设备库：设备台账与节点，不含基线、事件、分类器。"""
    path = _unique_tmp(".json")
    try:
        result = _engine.export_device_library(path)
        return _download_json(path, "acoustic_device_library.json", result)
    finally:
        if os.path.exists(path):
            os.remove(path)


@app.post("/api/device-library/import")
async def import_device_library(file: UploadFile = File(...), conflict: str = "merge",
                                device_map: str = ""):
    """导入设备库：独立恢复设备台账与节点。"""
    if conflict not in ("merge", "overwrite", "skip"):
        raise HTTPException(400, "conflict 必须是 merge/overwrite/skip")
    mapping = _parse_device_map(device_map)
    tmp_path = _unique_tmp(".json")
    try:
        data = _read_upload_limited(file)
        with open(tmp_path, "wb") as f:
            f.write(data)
        ok, _ = _engine.verify_device_library(tmp_path)
        if not ok:
            ok_feature, _ = _engine.verify_library(tmp_path)
            if ok_feature:
                raise HTTPException(400, "文件类型不匹配：这是特征库包，请从特征库导入入口上传")
            raise HTTPException(400, "校验失败：文件损坏或校验和不匹配")
        return _engine.import_device_library(tmp_path, conflict, mapping)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.get("/api/migration/link-status")
def migration_link_status():
    """设备库与特征库关联状态：孤儿基线/事件/节点检查。"""
    return _engine.migration_link_status()


@app.post("/api/migration/repair")
def repair_migration_links(mode: str = "create_devices"):
    """修复断链：create_devices 补建缺失设备，remove_orphans 删除孤儿数据。"""
    try:
        return _engine.repair_links(mode)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/feature-library/export")
def export_library():
    """导出特征库为可下载文件（默认脱敏，不含原始音频）。"""
    path = _unique_tmp(".json")
    try:
        result = _engine.export_library(path, desensitized=True)
        return _download_json(path, "acoustic_feature_library.json", result)
    finally:
        if os.path.exists(path):
            os.remove(path)


@app.post("/api/feature-library/import")
async def import_library(file: UploadFile = File(...), conflict: str = "merge",
                         link_policy: str = "auto_create", device_map: str = ""):
    """导入特征库：校验后按冲突策略与关联策略合并。"""
    if conflict not in ("merge", "overwrite", "skip"):
        raise HTTPException(400, "conflict 必须是 merge/overwrite/skip")
    if link_policy not in ("auto_create", "strict", "map", "ignore"):
        raise HTTPException(400, "link_policy 必须是 auto_create/strict/map/ignore")
    mapping = _parse_device_map(device_map)
    tmp_path = _unique_tmp(".json")
    try:
        data = _read_upload_limited(file)
        with open(tmp_path, "wb") as f:
            f.write(data)
        ok, _ = _engine.verify_library(tmp_path)
        if not ok:
            ok_device, _ = _engine.verify_device_library(tmp_path)
            if ok_device:
                raise HTTPException(400, "文件类型不匹配：这是设备库包，请从设备库导入入口上传")
            raise HTTPException(400, "校验失败：文件损坏或校验和不匹配")
        return _engine.import_library(tmp_path, conflict, link_policy, mapping)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.get("/api/reports")
def reports():
    state = _engine.global_state()
    total = len(state)
    fault = sum(1 for v in state.values() if v["state"] == "fault")
    return {"total_devices": total, "fault_devices": fault, "states": state}
