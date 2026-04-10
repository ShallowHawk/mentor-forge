# Windows 转录 Worker 设置提示词

将以下内容完整粘贴给 Windows 本上的 Claude Code：

---

## 任务

你需要把这台 Windows 电脑设置成一个 **音频转录服务器**。另一台 Mac 电脑上有一个叫 mentor-forge 的项目，需要大量的语音转文字（Whisper ASR），但 Mac 的 M1 芯片跑得太慢。所以我们要把转录任务分给你这台 Windows。

## 具体步骤

### Step 1: 安装 Tailscale（零配置 VPN）

1. 去 https://tailscale.com/download 下载 Windows 版本
2. 安装并登录（用 GitHub 或 Google 账号）
3. 安装完成后运行 `tailscale status`，记下这台机器的 Tailscale IP（类似 100.x.x.x）
4. 告诉我这个 IP，我会在 Mac 上也装 Tailscale 并加入同一个 tailnet

### Step 2: 克隆 mentor-forge 项目

```bash
cd ~
git clone https://github.com/shallowhawk/mentor-forge.git
cd mentor-forge
```

如果仓库是私有的，我会给你 SSH key 或 token。

### Step 3: 安装 Python 环境

```bash
# 确保有 Python 3.10+
python --version

# 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 安装依赖
pip install fastapi uvicorn faster-whisper yt-dlp ffmpeg-python
```

如果有 NVIDIA GPU：
```bash
# 安装 CUDA 版本的 faster-whisper（更快）
pip install faster-whisper[cuda]
```

确认 GPU 可用：
```python
import torch
print(torch.cuda.is_available())  # 应该是 True
print(torch.cuda.get_device_name(0))  # 显示 GPU 型号
```

### Step 4: 创建转录 API 服务

创建文件 `transcribe_server.py`：

```python
"""
Mentor-Forge 远程转录服务器
运行在 Windows GPU 机器上，接收音频文件，返回转录文本。
"""

import os
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import uvicorn

app = FastAPI(title="Mentor-Forge Transcribe Worker")

# 全局模型实例（懒加载）
_model = None

def get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        # 有 GPU 用 large-v3 + float16，没有就用 base + int8
        import torch
        if torch.cuda.is_available():
            print("GPU detected, loading large-v3 model...")
            _model = WhisperModel("large-v3", device="cuda", compute_type="float16")
        else:
            print("No GPU, loading base model...")
            _model = WhisperModel("base", device="cpu", compute_type="int8")
    return _model


@app.get("/health")
def health():
    """健康检查"""
    import torch
    return {
        "status": "ok",
        "gpu": torch.cuda.is_available(),
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none",
        "model_loaded": _model is not None
    }


@app.post("/transcribe")
async def transcribe(
    audio: UploadFile = File(...),
    language: str = "zh",
    model_size: str = "auto"
):
    """
    接收音频文件，返回转录文本。
    
    - audio: 音频文件（mp3, wav, m4a, etc.）
    - language: 语言代码（zh, en, ja, etc.）
    - model_size: whisper 模型大小（auto/tiny/base/small/medium/large-v3）
    """
    start_time = time.time()
    
    # 保存上传的音频到临时文件
    suffix = Path(audio.filename).suffix or ".mp3"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await audio.read()
        tmp.write(content)
        tmp_path = tmp.name
    
    try:
        model = get_model()
        
        # 转录
        segments, info = model.transcribe(
            tmp_path,
            language=language,
            beam_size=5,
            vad_filter=True,  # 过滤静音段
            vad_parameters=dict(min_silence_duration_ms=500)
        )
        
        # 收集结果
        text_segments = []
        for segment in segments:
            text_segments.append({
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": segment.text.strip()
            })
        
        full_text = "\n".join(s["text"] for s in text_segments)
        duration = time.time() - start_time
        
        return JSONResponse({
            "status": "ok",
            "language": info.language,
            "language_probability": round(info.language_probability, 2),
            "duration_seconds": round(info.duration, 1),
            "transcribe_time_seconds": round(duration, 1),
            "segments_count": len(text_segments),
            "text": full_text,
            "segments": text_segments
        })
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        os.unlink(tmp_path)


@app.post("/transcribe_url")
async def transcribe_url(
    url: str,
    language: str = "zh"
):
    """
    给一个视频 URL，自动下载音频并转录。
    支持 Bilibili 和 YouTube。
    """
    import subprocess
    start_time = time.time()
    
    # 用 yt-dlp 下载音频
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_path = os.path.join(tmpdir, "audio.mp3")
        
        cmd = [
            "yt-dlp",
            "-x",  # extract audio
            "--audio-format", "mp3",
            "--audio-quality", "5",  # 中等质量，够用
            "-o", audio_path,
            url
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise HTTPException(status_code=400, detail=f"Download failed: {result.stderr[:500]}")
        
        # 找到实际的音频文件（yt-dlp 可能加后缀）
        actual_files = list(Path(tmpdir).glob("audio*"))
        if not actual_files:
            raise HTTPException(status_code=400, detail="No audio file produced")
        
        actual_path = str(actual_files[0])
        
        # 转录
        model = get_model()
        segments, info = model.transcribe(
            actual_path,
            language=language,
            beam_size=5,
            vad_filter=True
        )
        
        text_segments = []
        for segment in segments:
            text_segments.append({
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": segment.text.strip()
            })
        
        full_text = "\n".join(s["text"] for s in text_segments)
        duration = time.time() - start_time
        
        return JSONResponse({
            "status": "ok",
            "url": url,
            "language": info.language,
            "duration_seconds": round(info.duration, 1),
            "transcribe_time_seconds": round(duration, 1),
            "text": full_text,
            "segments": text_segments
        })


if __name__ == "__main__":
    print("Starting Mentor-Forge Transcribe Worker...")
    print("API docs: http://0.0.0.0:8787/docs")
    # 预加载模型
    get_model()
    uvicorn.run(app, host="0.0.0.0", port=8787)
```

### Step 5: 启动服务

```bash
cd ~/mentor-forge
.venv\Scripts\activate
python transcribe_server.py
```

服务会在 `http://0.0.0.0:8787` 启动。通过 Tailscale，Mac 可以用 `http://100.x.x.x:8787` 访问。

### Step 6: 测试

在 Windows 本地测试：
```bash
# 健康检查
curl http://localhost:8787/health

# 测试 URL 转录（用一个短视频）
curl -X POST "http://localhost:8787/transcribe_url?url=https://www.bilibili.com/video/BV1dE411L7CN&language=zh"
```

### Step 7: 设置开机自启（可选）

创建一个 `start_worker.bat`：
```bat
@echo off
cd %USERPROFILE%\mentor-forge
call .venv\Scripts\activate
python transcribe_server.py
```

把这个 bat 文件的快捷方式放到 `shell:startup` 文件夹（Win+R 输入 `shell:startup`）。

---

## 完成后告诉我

设置完成后，把以下信息告诉我：
1. Tailscale IP（100.x.x.x）
2. GPU 型号
3. `curl http://localhost:8787/health` 的输出
4. 一次转录测试的结果（耗时多少秒）

我会在 Mac 上配置 ingest.py 使用远程 API。

---

## API 接口说明

| 端点 | 方法 | 用途 |
|------|------|------|
| `/health` | GET | 健康检查，返回 GPU 状态 |
| `/transcribe` | POST | 上传音频文件转录 |
| `/transcribe_url` | POST | 给 URL 直接下载+转录 |
| `/docs` | GET | Swagger API 文档（自动生成）|
