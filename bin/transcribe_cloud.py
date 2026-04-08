#!/usr/bin/env python3
"""
DashScope Paraformer ASR 批量转录脚本。

使用 paraformer-realtime-v2 模型，通过 Recognition.call() 同步接口
转录本地 WAV 文件（单声道 16kHz PCM）。

用法:
    python bin/transcribe_cloud.py [--input-dir DIR] [--output-dir DIR] [--model MODEL] [--file FILE]

示例:
    # 批量处理所有 WAV
    python bin/transcribe_cloud.py

    # 只处理一个文件
    python bin/transcribe_cloud.py --file BV14DUBBkEsU.wav

环境变量:
    DASHSCOPE_API_KEY  — DashScope API Key（也可在 ~/.mentors/config.json 中配置）
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

# 清除代理，避免干扰 WebSocket 连接
for var in [
    "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
    "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy",
]:
    os.environ.pop(var, None)

import dashscope
from dashscope.audio.asr import Recognition, RecognitionCallback, RecognitionResult

MENTORS_DIR = Path.home() / ".mentors"
DEFAULT_INPUT_DIR = MENTORS_DIR / "raw" / "da-bing" / "mono"
DEFAULT_OUTPUT_DIR = MENTORS_DIR / "transcripts" / "da-bing-dashscope"
CONFIG_FILE = MENTORS_DIR / "config.json"

DEFAULT_MODEL = "paraformer-realtime-v2"


def load_api_key() -> str:
    """从环境变量或配置文件加载 API Key。"""
    key = os.environ.get("DASHSCOPE_API_KEY")
    if key:
        return key
    if CONFIG_FILE.exists():
        config = json.loads(CONFIG_FILE.read_text())
        key = config.get("dashscope_api_key")
        if key:
            return key
    print("错误: 未找到 DASHSCOPE_API_KEY。请设置环境变量或在 ~/.mentors/config.json 中配置。")
    sys.exit(1)


def transcribe_file(
    wav_path: Path,
    model: str = DEFAULT_MODEL,
) -> dict:
    """
    转录单个 WAV 文件。

    返回:
        {
            "text": str,           # 完整转录文本
            "sentences": list,     # 带时间戳的句子列表
            "char_count": int,
            "sentence_count": int,
            "duration_ms": int,    # 音频时长（毫秒）
            "elapsed_s": float,    # 转录耗时（秒）
        }
    """
    # RecognitionCallback 是必填参数，但同步 call() 模式下
    # 回调不一定被调用，我们直接从返回的 result 对象中提取数据。
    callback = RecognitionCallback()

    rec = Recognition(
        model=model,
        callback=callback,
        format="wav",
        sample_rate=16000,
    )

    start = time.time()
    result = rec.call(file=str(wav_path))
    elapsed = time.time() - start

    if result.status_code != 200:
        raise RuntimeError(
            f"ASR 失败: status={result.status_code}, "
            f"code={getattr(result, 'code', '?')}, "
            f"message={getattr(result, 'message', '?')}"
        )

    sentences_raw = result.get_sentence()
    if not isinstance(sentences_raw, list):
        sentences_raw = [sentences_raw] if sentences_raw else []

    # 只取 sentence_end=True 的完整句子
    sentences = []
    for s in sentences_raw:
        if s.get("sentence_end"):
            sentences.append({
                "text": s.get("text", ""),
                "begin_time": s.get("begin_time", 0),
                "end_time": s.get("end_time", 0),
            })

    full_text = "".join(s["text"] for s in sentences)
    duration_ms = sentences[-1]["end_time"] if sentences else 0

    return {
        "text": full_text,
        "sentences": sentences,
        "char_count": len(full_text),
        "sentence_count": len(sentences),
        "duration_ms": duration_ms,
        "elapsed_s": round(elapsed, 1),
    }


def save_transcript(result: dict, output_path: Path, bvid: str):
    """保存转录结果为 .md 和 .json 两种格式。"""
    # Markdown 格式 — 纯文本，方便阅读和后续 LLM 处理
    md_path = output_path / f"{bvid}.md"
    md_path.write_text(result["text"], encoding="utf-8")

    # JSON 格式 — 带时间戳，方便程序处理
    json_path = output_path / f"{bvid}.json"
    json_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return md_path, json_path


def main():
    parser = argparse.ArgumentParser(
        description="DashScope Paraformer ASR 批量转录"
    )
    parser.add_argument(
        "--input-dir", type=Path, default=DEFAULT_INPUT_DIR,
        help=f"输入 WAV 目录 (default: {DEFAULT_INPUT_DIR})",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
        help=f"输出目录 (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--model", default=DEFAULT_MODEL,
        help=f"ASR 模型 (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--file", type=str, default=None,
        help="只处理指定的文件名（如 BV14DUBBkEsU.wav）",
    )
    args = parser.parse_args()

    # 加载 API Key
    api_key = load_api_key()
    dashscope.api_key = api_key

    # 创建输出目录
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # 收集要处理的文件
    if args.file:
        wav_path = args.input_dir / args.file
        if not wav_path.exists():
            print(f"错误: 文件不存在: {wav_path}")
            sys.exit(1)
        wav_files = [wav_path]
    else:
        wav_files = sorted(args.input_dir.glob("*.wav"))

    if not wav_files:
        print(f"错误: 在 {args.input_dir} 中未找到 WAV 文件")
        sys.exit(1)

    print(f"DashScope ASR 批量转录")
    print(f"  模型: {args.model}")
    print(f"  输入: {args.input_dir}")
    print(f"  输出: {args.output_dir}")
    print(f"  文件数: {len(wav_files)}")
    print()

    # 逐个处理
    results_summary = []
    success = 0
    failed = 0

    for i, wav_path in enumerate(wav_files):
        bvid = wav_path.stem
        print(f"[{i+1}/{len(wav_files)}] {bvid}", end=" ... ", flush=True)

        # 检查是否已经转录过
        existing_md = args.output_dir / f"{bvid}.md"
        if existing_md.exists() and existing_md.stat().st_size > 0:
            print("已存在，跳过")
            success += 1
            continue

        try:
            result = transcribe_file(wav_path, model=args.model)
            md_path, json_path = save_transcript(result, args.output_dir, bvid)
            print(
                f"{result['char_count']}字, "
                f"{result['sentence_count']}句, "
                f"{result['elapsed_s']}s"
            )
            results_summary.append({
                "bvid": bvid,
                "status": "ok",
                "chars": result["char_count"],
                "sentences": result["sentence_count"],
                "duration_ms": result["duration_ms"],
                "elapsed_s": result["elapsed_s"],
            })
            success += 1
        except Exception as e:
            print(f"失败: {e}")
            results_summary.append({
                "bvid": bvid,
                "status": "error",
                "error": str(e),
            })
            failed += 1

    # 保存批量处理 manifest
    manifest = {
        "model": args.model,
        "input_dir": str(args.input_dir),
        "output_dir": str(args.output_dir),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total": len(wav_files),
        "success": success,
        "failed": failed,
        "files": results_summary,
    }
    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print()
    print(f"完成: {success}/{len(wav_files)} 成功, {failed} 失败")
    print(f"输出目录: {args.output_dir}")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
