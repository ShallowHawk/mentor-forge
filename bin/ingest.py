#!/usr/bin/env python3
"""
mentor-forge ingest: 视频发现 + 字幕/ASR 转录
用法: python bin/ingest.py <name_or_uid> --platform bilibili|youtube [--count N] [--strategy popular|recent|manual] [--dry-run]
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

MENTORS_DIR = Path.home() / ".mentors"
CONFIG_FILE = MENTORS_DIR / "config.json"


def load_config():
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    return {"asr_engine": "whisper"}


def slugify(name: str) -> str:
    """Convert a name to a filesystem-safe slug."""
    return name.lower().replace(" ", "-").replace("/", "-").replace("\\", "-")


# ─── B站 ───────────────────────────────────────────────

async def bilibili_search(query: str):
    """Search for a Bilibili UP主 by name. Returns list of candidates."""
    from bilibili_api import search
    result = await search.search_by_type(query, search_type=search.SearchObjectType.USER)
    candidates = []
    if result and "result" in result:
        for u in result["result"][:5]:
            candidates.append({
                "mid": u.get("mid"),
                "name": u.get("uname"),
                "fans": u.get("fans", 0),
            })
    return candidates


async def bilibili_get_videos(mid: int, count: int = 10, order: str = "popular"):
    """Get video list for a Bilibili UP主."""
    from bilibili_api import user
    order_map = {"popular": user.VideoOrder.VIEW, "recent": user.VideoOrder.PUBDATE}
    u = user.User(mid)
    vids = await u.get_videos(order=order_map.get(order, user.VideoOrder.VIEW), pn=1, ps=count)
    video_list = vids.get("list", {}).get("vlist", [])
    return [
        {
            "bvid": v["bvid"],
            "title": v["title"],
            "play": v.get("play", 0),
            "duration": v.get("length", ""),
            "url": f"https://www.bilibili.com/video/{v['bvid']}",
        }
        for v in video_list[:count]
    ]


# ─── 下载 + 字幕 + ASR ─────────────────────────────────

def check_subtitles(url: str) -> str | None:
    """Check if subtitles are available. Returns subtitle file path or None."""
    result = subprocess.run(
        ["yt-dlp", "--list-subs", "--cookies-from-browser", "chrome", url],
        capture_output=True, text=True, timeout=30,
    )
    output = result.stdout + result.stderr
    # Look for actual subtitle languages (not just danmaku)
    for line in output.split("\n"):
        line_lower = line.lower().strip()
        if any(lang in line_lower for lang in ["zh-hans", "zh-cn", "ai-zh", "zh", "en"]):
            if "danmaku" not in line_lower and "xml" not in line_lower:
                return "available"
    return None


def download_subtitles(url: str, output_dir: Path, bvid: str) -> str | None:
    """Download subtitles and return path to subtitle text file."""
    sub_file = output_dir / f"{bvid}.srt"
    result = subprocess.run(
        [
            "yt-dlp", "--write-subs", "--sub-langs", "zh-Hans,zh-CN,zh,ai-zh,en",
            "--skip-download", "--cookies-from-browser", "chrome",
            "-o", str(output_dir / f"{bvid}.%(ext)s"),
            url,
        ],
        capture_output=True, text=True, timeout=60,
    )
    # Find downloaded subtitle file
    for ext in [".srt", ".vtt", ".ass", ".json3"]:
        for f in output_dir.glob(f"{bvid}*{ext}"):
            return str(f)
    return None


def download_audio(url: str, output_dir: Path, bvid: str) -> str | None:
    """Download audio only. Returns path to audio file."""
    result = subprocess.run(
        [
            "yt-dlp", "-x", "--audio-format", "mp3",
            "--cookies-from-browser", "chrome",
            "-o", str(output_dir / f"{bvid}.%(ext)s"),
            url,
        ],
        capture_output=True, text=True, timeout=120,
    )
    audio_file = output_dir / f"{bvid}.mp3"
    if audio_file.exists():
        return str(audio_file)
    # Try other extensions
    for f in output_dir.glob(f"{bvid}.*"):
        if f.suffix in [".mp3", ".m4a", ".wav", ".ogg"]:
            return str(f)
    return None


def transcribe_audio(audio_path: str, output_path: str, config: dict) -> dict:
    """Transcribe audio file using configured ASR engine. Returns metadata."""
    engine = config.get("asr_engine", "whisper")

    from faster_whisper import WhisperModel
    model_size = config.get("whisper_model", "medium")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")

    start = time.time()
    segments, info = model.transcribe(audio_path, language="zh", beam_size=5)

    texts = []
    for seg in segments:
        texts.append(seg.text.strip())

    transcript = "\n".join(texts)
    elapsed = time.time() - start

    Path(output_path).write_text(transcript, encoding="utf-8")

    return {
        "duration_s": info.duration,
        "language": info.language,
        "confidence": info.language_probability,
        "asr_time_s": elapsed,
        "chars": len(transcript),
    }


# ─── 主流程 ─────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="Mentor Forge: Ingest videos")
    parser.add_argument("query", help="UP主名称、UID 或频道 URL")
    parser.add_argument("--platform", default="bilibili", choices=["bilibili", "youtube"])
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--strategy", default="popular", choices=["popular", "recent", "manual"])
    parser.add_argument("--dry-run", action="store_true", help="只显示计划，不实际下载")
    args = parser.parse_args()

    config = load_config()

    # Step 1: 定位博主
    print(f"🔍 搜索: {args.query} ({args.platform})")

    if args.platform == "bilibili":
        if args.query.isdigit():
            mid = int(args.query)
            print(f"  使用 UID: {mid}")
        else:
            candidates = await bilibili_search(args.query)
            if not candidates:
                print("❌ 未找到该 UP主。请检查名称或直接提供 UID。")
                sys.exit(1)
            print("  找到候选:")
            for i, c in enumerate(candidates):
                print(f"    [{i+1}] {c['name']} (mid={c['mid']}, fans={c['fans']})")
            mid = candidates[0]["mid"]
            print(f"  → 使用第一个: {candidates[0]['name']} (mid={mid})")

        videos = await bilibili_get_videos(mid, count=args.count, order=args.strategy)
    else:
        print("YouTube 支持待实现")
        sys.exit(1)

    if not videos:
        print("❌ 未找到视频")
        sys.exit(1)

    slug = slugify(args.query)
    raw_dir = MENTORS_DIR / "raw" / slug
    transcript_dir = MENTORS_DIR / "transcripts" / slug
    raw_dir.mkdir(parents=True, exist_ok=True)
    transcript_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n📋 找到 {len(videos)} 个视频:")
    for v in videos:
        print(f"  [{v['play']:>8} plays] {v['title'][:50]}")

    if args.dry_run:
        print("\n🏃 Dry run 完成。不实际下载。")
        return

    # Step 2-4: 逐个处理
    manifest = {"query": args.query, "mid": mid, "platform": args.platform, "videos": []}
    success_count = 0

    for i, v in enumerate(videos):
        bvid = v["bvid"]
        print(f"\n[{i+1}/{len(videos)}] {v['title'][:40]}...")

        entry = {"bvid": bvid, "title": v["title"], "url": v["url"], "status": "pending"}

        # 字幕检查
        print("  检查字幕...", end=" ")
        has_subs = check_subtitles(v["url"])

        if has_subs:
            print("✅ 有字幕，下载中...")
            sub_path = download_subtitles(v["url"], transcript_dir, bvid)
            if sub_path:
                entry["status"] = "subtitle"
                entry["transcript_path"] = sub_path
                success_count += 1
                print(f"  → 字幕已保存: {sub_path}")
                manifest["videos"].append(entry)
                continue

        print("❌ 无字幕，下载音频...")
        audio_path = download_audio(v["url"], raw_dir, bvid)
        if not audio_path:
            print("  ⚠️ 下载失败，跳过")
            entry["status"] = "download_failed"
            manifest["videos"].append(entry)
            continue

        print(f"  音频: {audio_path}")
        print("  ASR 转录中...")

        transcript_path = str(transcript_dir / f"{bvid}.md")
        try:
            meta = transcribe_audio(audio_path, transcript_path, config)
            entry["status"] = "asr"
            entry["transcript_path"] = transcript_path
            entry["asr_meta"] = meta
            success_count += 1
            print(f"  → 转录完成: {meta['chars']}字, {meta['asr_time_s']:.0f}s")
        except Exception as e:
            print(f"  ⚠️ ASR 失败: {e}")
            entry["status"] = "asr_failed"

        manifest["videos"].append(entry)

    # 保存 manifest
    manifest["success_count"] = success_count
    manifest["total_count"] = len(videos)
    manifest["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    manifest_path = raw_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))

    print(f"\n{'='*50}")
    print(f"✅ 完成: {success_count}/{len(videos)} 个视频成功转录")
    print(f"📁 转录文件: {transcript_dir}")
    print(f"📋 Manifest: {manifest_path}")

    if success_count < 3:
        print(f"\n⚠️ 成功数不足 3 个，建议增加视频数量或手动上传转录文本。")


if __name__ == "__main__":
    asyncio.run(main())
