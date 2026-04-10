# Windows Worker 混合说话人分离方案

将以下内容粘贴给 Windows 本上的 Claude Code：

---

## 任务

FunASR 的 CAM++ 说话人模型在多人会议场景下只能分出 2 个人（实际有 5 个）。需要增加一个混合方案：**pyannote 做说话人分离 + FunASR 做转录**。

pyannote-audio 是说话人分离最强的开源模型，之前 WhisperX 慢是因为 Whisper 转录慢，不是 pyannote 慢。我们只用 pyannote 的 diarization pipeline，不用 Whisper。

## 前提

- HF_TOKEN 已设置（pyannote 需要 HuggingFace token）
- pyannote.audio 已安装（之前装 WhisperX 时装了）
- FunASR 已安装且工作正常

## 实现

在 `transcribe_server.py` 新增端点 `/transcribe_hybrid`：

```python
@app.post("/transcribe_hybrid")
async def transcribe_hybrid(
    audio: UploadFile = File(...),
    num_speakers: int = 0,
    min_speakers: int = 2,
    max_speakers: int = 10,
    language: str = "zh",
):
    """
    混合方案：pyannote 做说话人分离 + FunASR 做转录。
    pyannote 擅长分人，FunASR 擅长中文转录。各取所长。
    
    - num_speakers: 精确说话人数（0=自动检测）
    - min_speakers / max_speakers: 范围限制（num_speakers=0时生效）
    """
    import torch
    import torchaudio
    from pyannote.audio import Pipeline
    
    start_time = time.time()
    
    suffix = Path(audio.filename).suffix or ".mp3"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await audio.read()
        tmp.write(content)
        tmp_path = tmp.name
    
    try:
        # Step 1: pyannote 做说话人分离（谁在什么时间说话）
        print(f"Step 1: pyannote diarization...")
        hf_token = os.environ.get("HF_TOKEN", "")
        pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            use_auth_token=hf_token
        )
        pipeline.to(torch.device("cuda"))
        
        diarization_params = {}
        if num_speakers > 0:
            diarization_params["num_speakers"] = num_speakers
        else:
            if min_speakers > 0:
                diarization_params["min_speakers"] = min_speakers
            if max_speakers > 0:
                diarization_params["max_speakers"] = max_speakers
        
        diarization = pipeline(tmp_path, **diarization_params)
        
        # Extract speaker segments
        speaker_segments = []
        for turn, _, speaker in diarization.itertracks(yield_label=True):
            speaker_segments.append({
                "start": turn.start,
                "end": turn.end,
                "speaker": speaker,
            })
        
        num_detected = len(set(s["speaker"] for s in speaker_segments))
        print(f"  pyannote detected {num_detected} speakers, {len(speaker_segments)} segments")
        
        # Step 2: FunASR 做转录（说了什么）
        print(f"Step 2: FunASR transcription...")
        model = get_funasr_model()  # 复用已有的 FunASR 模型
        
        # FunASR 转录（不用它的说话人分离，只用 ASR）
        from funasr import AutoModel
        asr_model = AutoModel(
            model="paraformer-zh",
            vad_model="fsmn-vad",
            device="cuda:0",
        )
        asr_result = asr_model.generate(input=tmp_path, batch_size_s=300)
        
        # 解析 FunASR 的 ASR 结果（带时间戳的文字段）
        asr_segments = []
        for item in asr_result:
            if isinstance(item, dict):
                for sent in item.get("sentence_info", []):
                    asr_segments.append({
                        "start": sent.get("start", 0) / 1000,
                        "end": sent.get("end", 0) / 1000,
                        "text": sent.get("text", "").strip(),
                    })
                # fallback: if no sentence_info, use timestamp from text
                if not item.get("sentence_info") and item.get("text"):
                    asr_segments.append({
                        "start": item.get("timestamp", [[0]])[0][0] / 1000 if item.get("timestamp") else 0,
                        "end": item.get("timestamp", [[0, 0]])[-1][-1] / 1000 if item.get("timestamp") else 0,
                        "text": item["text"].strip(),
                    })
        
        # Step 3: 合并（把 pyannote 的说话人标签 match 到 FunASR 的文字段上）
        print(f"Step 3: Merging {len(speaker_segments)} speaker segments with {len(asr_segments)} text segments...")
        
        merged = []
        for asr_seg in asr_segments:
            if not asr_seg["text"]:
                continue
            
            # 找这个时间段内占比最大的说话人
            mid_time = (asr_seg["start"] + asr_seg["end"]) / 2
            best_speaker = "UNKNOWN"
            best_overlap = 0
            
            for spk_seg in speaker_segments:
                # 计算重叠
                overlap_start = max(asr_seg["start"], spk_seg["start"])
                overlap_end = min(asr_seg["end"], spk_seg["end"])
                overlap = max(0, overlap_end - overlap_start)
                
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_speaker = spk_seg["speaker"]
            
            merged.append({
                "speaker": best_speaker,
                "start": round(asr_seg["start"], 2),
                "end": round(asr_seg["end"], 2),
                "text": asr_seg["text"],
            })
        
        # 生成输出文本
        full_text_parts = []
        for seg in merged:
            full_text_parts.append(f"[{seg['speaker']}] {seg['text']}")
        
        duration = time.time() - start_time
        
        return JSONResponse({
            "status": "ok",
            "engine": "hybrid (pyannote + funasr)",
            "num_speakers_detected": num_detected,
            "transcribe_time_seconds": round(duration, 1),
            "segments_count": len(merged),
            "text": "\n".join(full_text_parts),
            "segments": merged,
        })
        
    except Exception as e:
        import traceback
        raise HTTPException(status_code=500, detail=f"{str(e)}\n{traceback.format_exc()}")
    finally:
        os.unlink(tmp_path)
```

也加一个 URL 版本 `/transcribe_hybrid_url`，跟现有的 `_diarize_url` 一样的结构。

## 测试

用同一个会议录音的前 2 分钟测试，对比 FunASR 单独 vs 混合方案：

```bash
# 先用 ffmpeg 切前 2 分钟
ffmpeg -i "E:/path/to/meeting.mp3" -t 120 -y test_clip.mp3

# FunASR 单独（之前只分出 2 人）
curl -X POST "http://localhost:8787/transcribe_diarize" -F "audio=@test_clip.mp3" -F "num_speakers=5"

# 混合方案（pyannote 分离 + FunASR 转录）
curl -X POST "http://localhost:8787/transcribe_hybrid" -F "audio=@test_clip.mp3" -F "num_speakers=5"
```

对比：
1. 检测到几个说话人？（目标 5 个）
2. 说话人切换是否合理？
3. 速度差多少？

把结果告诉我。

## 注意

- pyannote 的 diarization pipeline 第一次运行会下载模型（~1.5GB）
- 需要 HF_TOKEN 环境变量
- pyannote 模型需要先在 HuggingFace 上同意许可：
  - https://huggingface.co/pyannote/speaker-diarization-3.1
  - https://huggingface.co/pyannote/segmentation-3.0
