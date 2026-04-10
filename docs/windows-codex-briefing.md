# Windows Worker 情况说明 — 给 Codex 的 Briefing

> 把这段完整发给 Windows 电脑上的 Claude Code / Codex

---

## 你是谁

你是 mentor-forge 项目的 Windows GPU Worker 节点。Mac 端通过 Tailscale (100.109.52.75:8787) 调用你的 API。你上面跑着 `transcribe_server.py`，提供音频转录和说话人分离服务。

## 当前状态

你的 Worker 正在运行，以下功能正常：
- ✅ `/transcribe` — faster-whisper large-v3 (CUDA float16)
- ✅ `/transcribe_diarize` — FunASR (Paraformer + CAM++ speaker)
- ✅ `/transcribe_hybrid` — pyannote + FunASR（但 pyannote 极慢，见下方）

## 需要你立即修复的问题

### 问题 1: pyannote 极慢（最紧急）

**症状：** 30 秒的音频通过 `/transcribe_hybrid` 处理超过 30 分钟未完成。Mac 端两次请求都因 Read Timeout 失败（600s 和 1800s）。

**根因：** pyannote 的 `embedding_batch_size` 没有调优。参考 https://github.com/pyannote/pyannote-audio/discussions/1539，不调可以慢 37 倍。

**官方基准：** V100 GPU 上 1 小时音频 = 1.5 分钟（实时因子 2.5%）。RTX 3060 应该差不多。30 秒音频应该在 5 秒内完成。

**修复方法：** 在 `transcribe_server.py` 中，找到 pyannote pipeline 加载的位置，在 `pipeline.to(torch.device("cuda"))` 之后加上：

```python
# 关键性能优化 — 不加这两行会慢 37 倍
pipeline._segmentation.batch_size = 32
pipeline._embedding.batch_size = 32
```

如果 pipeline 是懒加载的，确保这两行在 pipeline 实例化之后、第一次 `.generate()` 调用之前执行。

**额外优化：** 在调用 pyannote 之前，把音频先转成 WAV 16kHz mono（pyannote 原生格式，避免解码开销）：

```python
import subprocess
wav_path = tmp_path.rsplit('.', 1)[0] + '.wav'
subprocess.run([
    'ffmpeg', '-i', tmp_path, '-ar', '16000', '-ac', '1', '-y', '-loglevel', 'quiet', wav_path
], check=True)
# 用 wav_path 而不是 tmp_path 传给 pipeline
diarization = pipeline(wav_path, **diarization_params)
```

### 问题 2: 开启 Tailscale SSH（重要）

Mac 端想通过 SSH 远程操作你，但你没开 SSH 服务。请安装并启动 OpenSSH Server：

```powershell
# 安装 OpenSSH Server
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0

# 启动并设为自动启动
Start-Service sshd
Set-Service -Name sshd -StartupType Automatic

# 确认防火墙规则存在
Get-NetFirewallRule -Name *ssh*

# 测试
ssh localhost hostname
```

装完后 Mac 就能通过 `ssh 100.109.52.75` 直接连过来，以后就不用来回传话了。

### 问题 3: FunASR 说话人数不准（次要）

FunASR 的 CAM++ 在 5 人会议场景下只分出了 2 个说话人。这是 CAM++ 聚类模型的固有局限。

修复 pyannote 性能后，`/transcribe_hybrid` 端点（pyannote 分离 + FunASR 转录）应该能正确分出 5 个人。这是最优方案。

## 修复后验证

修完重启 Worker 后，跑这个测试：

```bash
# 切前 30 秒
ffmpeg -i "E:/workspace/meeting-test.mp3" -t 30 -y test_30s.mp3

# 测试 hybrid
curl -X POST "http://localhost:8787/transcribe_hybrid" ^
  -F "audio=@test_30s.mp3" ^
  -F "num_speakers=5" ^
  -F "language=zh"
```

**期望结果：**
- 耗时 < 30 秒（30 秒音频不该比音频本身长）
- 检测到 2+ 说话人（短片段可能检测不到 5 个，但不该只有 1 个）

如果 30 秒音频处理仍超过 60 秒，说明优化没生效，检查：
1. `batch_size` 是否真的被设置了（打印 `pipeline._embedding.batch_size` 确认）
2. pipeline 是否在 CUDA 上（打印 `pipeline.device` 确认）
3. 是否有其他请求在占用 GPU

## 当前 Worker 代码位置

- 主服务: `E:/workspace/mentor-forge/transcribe_server.py`
- 启动脚本: `E:/workspace/mentor-forge/start_worker.bat`
- 依赖: `E:/workspace/mentor-forge/requirements-worker.txt`

## Mac 端的调用方式

Mac 端用这个调用你：
```python
session = requests.Session()
session.trust_env = False  # 绕过 Mac 的 SOCKS 代理
resp = session.post("http://100.109.52.75:8787/transcribe_hybrid", ...)
```

`trust_env = False` 是必须的，否则 Mac 的 SOCKS 代理会截胡。

## 优先级

1. 🔴 修 pyannote batch_size（1 行代码，影响最大）
2. 🟡 开 SSH（一次性操作，以后远程方便）
3. 🟢 验证 hybrid 端点能正确分出多说话人
