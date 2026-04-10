# Windows Worker 说话人分离升级提示词

将以下内容粘贴给 Windows 本上的 Claude Code：

---

## 任务

在现有的 mentor-forge 转录 Worker（transcribe_server.py，端口 8787）上增加 **说话人分离（Speaker Diarization）** 功能。需要装两个方案并对比效果。

当前 Worker 状态：
- 已运行 faster-whisper large-v3 + CUDA float16
- RTX 3060 Laptop GPU (12GB VRAM)
- Tailscale IP: 100.109.52.75
- 服务端口: 8787

## 方案 1: FunASR 本地（推荐主力方案）

FunASR 是阿里开源的语音识别框架，中文效果最好，内置说话人分离。

### 安装

```bash
cd E:\workspace\mentor-forge
.venv\Scripts\activate
pip install funasr modelscope torch torchaudio
```

### 在 transcribe_server.py 中新增端点 `/transcribe_diarize`

```python
from funasr import AutoModel

# 全局 FunASR 模型（懒加载）
_funasr_model = None

def get_funasr_model():
    global _funasr_model
    if _funasr_model is None:
        print("Loading FunASR Paraformer + VAD + Speaker model...")
        _funasr_model = AutoModel(
            model="paraformer-zh",
            vad_model="fsmn-vad",
            spk_model="cam++",
            vad_kwargs={"max_single_segment_time": 60000},
            device="cuda:0",
        )
        print("FunASR model loaded.")
    return _funasr_model


@app.post("/transcribe_diarize")
async def transcribe_diarize(
    audio: UploadFile = File(...),
    num_speakers: int = 2,
    language: str = "zh",
):
    """
    转录 + 说话人分离。返回每句话的说话人标签。
    
    - audio: 音频文件
    - num_speakers: 预期说话人数量（默认2）
    - language: 语言
    """
    start_time = time.time()
    
    suffix = Path(audio.filename).suffix or ".mp3"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await audio.read()
        tmp.write(content)
        tmp_path = tmp.name
    
    try:
        model = get_funasr_model()
        
        result = model.generate(
            input=tmp_path,
            batch_size_s=300,  # 300 seconds per batch
        )
        
        # Parse FunASR output
        segments = []
        full_text_parts = []
        
        for item in result:
            if isinstance(item, dict):
                sentence_list = item.get("sentence_info", [])
                text = item.get("text", "")
                
                if sentence_list:
                    for sent in sentence_list:
                        seg = {
                            "speaker": f"SPEAKER_{sent.get('spk', 0):02d}",
                            "start": round(sent.get("start", 0) / 1000, 2),
                            "end": round(sent.get("end", 0) / 1000, 2),
                            "text": sent.get("text", "").strip(),
                        }
                        segments.append(seg)
                        full_text_parts.append(f"[{seg['speaker']}] {seg['text']}")
                elif text:
                    full_text_parts.append(text)
        
        duration = time.time() - start_time
        
        return JSONResponse({
            "status": "ok",
            "engine": "funasr",
            "num_speakers_detected": len(set(s["speaker"] for s in segments)),
            "transcribe_time_seconds": round(duration, 1),
            "segments_count": len(segments),
            "text": "\n".join(full_text_parts),
            "segments": segments,
        })
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        os.unlink(tmp_path)
```

### 也加一个 URL 版本 `/transcribe_diarize_url`

```python
@app.post("/transcribe_diarize_url")
async def transcribe_diarize_url(
    url: str,
    num_speakers: int = 2,
    language: str = "zh",
):
    """给 URL，下载音频后转录 + 说话人分离。"""
    import subprocess
    start_time = time.time()
    
    with tempfile.TemporaryDirectory() as tmpdir:
        audio_path = os.path.join(tmpdir, "audio.mp3")
        cmd = [
            "yt-dlp", "-x", "--audio-format", "mp3",
            "--audio-quality", "5", "-o", audio_path, url
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise HTTPException(status_code=400, detail=f"Download failed: {result.stderr[:500]}")
        
        actual_files = list(Path(tmpdir).glob("audio*"))
        if not actual_files:
            raise HTTPException(status_code=400, detail="No audio file produced")
        
        model = get_funasr_model()
        result = model.generate(input=str(actual_files[0]), batch_size_s=300)
        
        segments = []
        full_text_parts = []
        for item in result:
            if isinstance(item, dict):
                for sent in item.get("sentence_info", []):
                    seg = {
                        "speaker": f"SPEAKER_{sent.get('spk', 0):02d}",
                        "start": round(sent.get("start", 0) / 1000, 2),
                        "end": round(sent.get("end", 0) / 1000, 2),
                        "text": sent.get("text", "").strip(),
                    }
                    segments.append(seg)
                    full_text_parts.append(f"[{seg['speaker']}] {seg['text']}")
        
        duration = time.time() - start_time
        return JSONResponse({
            "status": "ok",
            "engine": "funasr",
            "url": url,
            "num_speakers_detected": len(set(s["speaker"] for s in segments)),
            "transcribe_time_seconds": round(duration, 1),
            "text": "\n".join(full_text_parts),
            "segments": segments,
        })
```

## 方案 2: WhisperX + pyannote（作为对比）

### 安装

```bash
pip install whisperx pyannote.audio
```

需要 HuggingFace token（免费注册）：
1. 去 https://huggingface.co/settings/tokens 创建 token
2. 去 https://huggingface.co/pyannote/speaker-diarization-3.1 接受模型许可
3. 去 https://huggingface.co/pyannote/segmentation-3.0 接受模型许可

```bash
# 设置 token
set HF_TOKEN=你的token
```

### 在 transcribe_server.py 中新增端点 `/transcribe_diarize_whisperx`

```python
@app.post("/transcribe_diarize_whisperx")
async def transcribe_diarize_whisperx(
    audio: UploadFile = File(...),
    num_speakers: int = 2,
    language: str = "zh",
):
    """WhisperX + pyannote 方案的说话人分离。用于和 FunASR 对比。"""
    import whisperx
    
    start_time = time.time()
    suffix = Path(audio.filename).suffix or ".mp3"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await audio.read()
        tmp.write(content)
        tmp_path = tmp.name
    
    try:
        hf_token = os.environ.get("HF_TOKEN", "")
        device = "cuda"
        
        # Step 1: Whisper transcribe
        model = whisperx.load_model("large-v3", device, compute_type="float16", language=language)
        audio_arr = whisperx.load_audio(tmp_path)
        result = model.transcribe(audio_arr, batch_size=16)
        
        # Step 2: Align
        align_model, align_metadata = whisperx.load_align_model(language_code=language, device=device)
        result = whisperx.align(result["segments"], align_model, align_metadata, audio_arr, device)
        
        # Step 3: Diarize
        diarize_model = whisperx.DiarizationPipeline(use_auth_token=hf_token, device=device)
        diarize_segments = diarize_model(audio_arr, min_speakers=num_speakers, max_speakers=num_speakers)
        result = whisperx.assign_word_speakers(diarize_segments, result)
        
        # Format output
        segments = []
        full_text_parts = []
        for seg in result["segments"]:
            speaker = seg.get("speaker", "UNKNOWN")
            entry = {
                "speaker": speaker,
                "start": round(seg["start"], 2),
                "end": round(seg["end"], 2),
                "text": seg["text"].strip(),
            }
            segments.append(entry)
            full_text_parts.append(f"[{speaker}] {entry['text']}")
        
        duration = time.time() - start_time
        return JSONResponse({
            "status": "ok",
            "engine": "whisperx",
            "num_speakers_detected": len(set(s["speaker"] for s in segments)),
            "transcribe_time_seconds": round(duration, 1),
            "text": "\n".join(full_text_parts),
            "segments": segments,
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        os.unlink(tmp_path)
```

## 效果对比测试

安装完两个方案后，用同一个大冰连麦视频测试。这种视频有明确的两个说话人（冰哥 + 连麦者）。

### 测试 1: FunASR 方案

```bash
curl -X POST "http://localhost:8787/transcribe_diarize_url?url=https://www.bilibili.com/video/BV14DUBBkEsU&num_speakers=2&language=zh"
```

### 测试 2: WhisperX 方案

```bash
curl -X POST "http://localhost:8787/transcribe_diarize_whisperx_url?url=https://www.bilibili.com/video/BV14DUBBkEsU&num_speakers=2&language=zh"
```

### 对比指标

对两个结果做以下对比：

1. **识别准确率** — 文字是否正确？哪个错误更少？
2. **说话人分离准确率** — 冰哥的话是否被正确标为 SPEAKER_00，连麦者是否被标为 SPEAKER_01？有没有混标？
3. **速度** — 各自耗时多少秒？
4. **分段质量** — 句子切分是否自然？有没有把一句话切成碎片？

把对比结果告诉我，格式：

```
| 指标 | FunASR | WhisperX |
|------|--------|----------|
| 文字准确率 | ?/10 | ?/10 |
| 说话人分离准确率 | ?/10 | ?/10 |
| 速度（秒） | ? | ? |
| 分段质量 | ?/10 | ?/10 |
```

---

## 完成后

1. 更新 `/health` 端点，增加 FunASR 模型状态
2. 告诉我哪个方案赢了
3. 我会在 Mac 端更新 ingest.py 支持 diarization 模式

## 新增 API 端点汇总

| 端点 | 方法 | 引擎 | 用途 |
|------|------|------|------|
| `/transcribe_diarize` | POST | FunASR | 上传音频 → 转录+说话人分离 |
| `/transcribe_diarize_url` | POST | FunASR | URL → 下载+转录+说话人分离 |
| `/transcribe_diarize_whisperx` | POST | WhisperX | 上传音频 → 对比方案 |
| `/health` | GET | — | 更新：显示 FunASR 加载状态 |
