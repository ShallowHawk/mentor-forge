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

# Force unbuffered output for progress visibility
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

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
    """Get video list for a Bilibili UP主. Paginates if count > 50.
    Falls back to search API if user endpoint returns 412."""
    from bilibili_api import user
    order_map = {"popular": user.VideoOrder.VIEW, "recent": user.VideoOrder.PUBDATE}
    u = user.User(mid)
    page_size = min(count, 50)  # B站 API 单页上限 50
    all_videos = []
    pn = 1

    # Try the direct user endpoint first
    try:
        while len(all_videos) < count:
            vids = await u.get_videos(order=order_map.get(order, user.VideoOrder.VIEW), pn=pn, ps=page_size)
            video_list = vids.get("list", {}).get("vlist", [])
            if not video_list:
                break
            all_videos.extend(video_list)
            pn += 1
            if len(video_list) < page_size:
                break  # No more pages
    except Exception as e:
        if "412" in str(e):
            print(f"  ⚠️ 用户视频接口被限流(412)，切换到搜索接口...")
            all_videos = await _bilibili_search_videos(mid, count)
        else:
            raise

    return [
        {
            "bvid": v["bvid"],
            "title": v["title"],
            "play": v.get("play", 0),
            "duration": v.get("length", ""),
            "url": f"https://www.bilibili.com/video/{v['bvid']}",
        }
        for v in all_videos[:count]
    ]


async def _bilibili_search_videos(mid: int, count: int):
    """Fallback: find videos by UP主 via search API when user endpoint is blocked."""
    import asyncio as _asyncio
    from bilibili_api import search, user

    # First get the UP主's name for search
    u = user.User(mid)
    try:
        info = await u.get_user_info()
        up_name = info.get("name", "")
    except Exception:
        up_name = str(mid)
    print(f"  搜索 UP主: {up_name} (mid={mid})")

    all_videos = []
    seen_bvids = set()
    queries = [up_name, f"{up_name} 连麦", f"{up_name} 大冰"]

    for query in queries:
        for page in range(1, 30):
            try:
                result = await search.search_by_type(
                    query,
                    search_type=search.SearchObjectType.VIDEO,
                    page=page,
                )
                if not result or "result" not in result or not result["result"]:
                    break
                new_count = 0
                for v in result["result"]:
                    v_mid = v.get("mid", 0)
                    bvid = v.get("bvid", "")
                    if v_mid == mid and bvid not in seen_bvids:
                        seen_bvids.add(bvid)
                        # Normalize to match vlist format
                        all_videos.append({
                            "bvid": bvid,
                            "title": v.get("title", "").replace('<em class="keyword">', "").replace("</em>", ""),
                            "play": v.get("play", 0),
                            "length": v.get("duration", ""),
                        })
                        new_count += 1
                print(f"    搜索 \"{query}\" 第{page}页: +{new_count} (累计 {len(all_videos)})")
                if len(all_videos) >= count:
                    break
                await _asyncio.sleep(0.5)
            except Exception as e:
                print(f"    搜索错误: {e}")
                break
        if len(all_videos) >= count:
            break
        await _asyncio.sleep(1)

    # Sort by play count (descending) to match "popular" strategy
    all_videos.sort(key=lambda v: v.get("play", 0), reverse=True)
    return all_videos


# ─── YouTube ──────────────────────────────────────────

def youtube_search_videos(query: str, count: int = 10) -> list[dict]:
    """Search YouTube for videos matching query. Returns list of video dicts.
    Uses multiple search queries to get diverse results and deduplicates."""
    import re

    # Build multiple search queries for diversity
    queries = [query]
    base = query.strip()
    # Add variant queries if the base is a person name
    if not any(kw in base.lower() for kw in ["interview", "keynote", "wwdc", "talk"]):
        queries.extend([
            f"{base} interview",
            f"{base} keynote",
            f"{base} presentation",
        ])

    all_videos = []
    seen_ids = set()
    per_query = max(count, 10)  # search more per query, deduplicate later

    for q in queries:
        search_count = min(per_query, 30)
        try:
            result = subprocess.run(
                [
                    "yt-dlp",
                    f"ytsearch{search_count}:{q}",
                    "--flat-playlist",
                    "--print", "%(id)s|%(title)s|%(view_count)s|%(duration)s",
                    "--no-download",
                ],
                capture_output=True, text=True, timeout=60,
            )
            for line in result.stdout.strip().split("\n"):
                if not line.strip() or "|" not in line:
                    continue
                parts = line.split("|", 3)
                if len(parts) < 4:
                    continue
                vid_id = parts[0].strip()
                if vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)
                try:
                    view_count = int(float(parts[2].strip())) if parts[2].strip() not in ("NA", "None", "") else 0
                except (ValueError, TypeError):
                    view_count = 0
                try:
                    duration = float(parts[3].strip()) if parts[3].strip() not in ("NA", "None", "") else 0
                except (ValueError, TypeError):
                    duration = 0
                all_videos.append({
                    "bvid": vid_id,  # reuse bvid field for consistency
                    "title": parts[1].strip(),
                    "play": view_count,
                    "duration": duration,
                    "url": f"https://www.youtube.com/watch?v={vid_id}",
                })
            print(f"  搜索 \"{q}\": 找到 {len([v for v in all_videos if v['bvid'] in seen_ids])} 个视频 (累计 {len(all_videos)})")
        except subprocess.TimeoutExpired:
            print(f"  ⚠️ 搜索超时: {q}")
        except Exception as e:
            print(f"  ⚠️ 搜索出错: {e}")

        if len(all_videos) >= count * 2:
            break

    # Sort by view count descending (most popular first)
    all_videos.sort(key=lambda v: v.get("play", 0), reverse=True)
    return all_videos[:count]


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
        capture_output=True, text=True, timeout=600,
    )
    audio_file = output_dir / f"{bvid}.mp3"
    if audio_file.exists():
        return str(audio_file)
    # Try other extensions
    for f in output_dir.glob(f"{bvid}.*"):
        if f.suffix in [".mp3", ".m4a", ".wav", ".ogg"]:
            return str(f)
    return None


_remote_down_since: float = 0  # timestamp when remote was last detected as down
_REMOTE_RETRY_INTERVAL = 300  # retry remote every 5 minutes


def transcribe_audio(audio_path: str, output_path: str, config: dict, diarize: bool = False) -> dict:
    """Transcribe audio file using configured ASR engine. Returns metadata.
    When engine=remote, falls back to local whisper if remote is unreachable.
    Remembers remote failure to avoid 30s timeout on every file.
    If diarize=True, uses FunASR for speaker diarization (remote only)."""
    global _remote_down_since
    engine = config.get("asr_engine", "whisper")

    if engine == "remote":
        # Skip remote if it was recently down (avoid 30s timeout per file)
        if _remote_down_since and (time.time() - _remote_down_since) < _REMOTE_RETRY_INTERVAL:
            print(f"  ⏩ Remote ASR 已知不可用，直接使用本地 whisper")
        else:
            try:
                result = _transcribe_remote(audio_path, output_path, config, diarize=diarize)
                _remote_down_since = 0  # remote is back
                return result
            except Exception as e:
                err_str = f"{type(e).__name__}: {e}"
                is_network = any(k in err_str for k in [
                    "ConnectTimeout", "ConnectionError", "ReadTimeout",
                    "Max retries", "timed out", "Connection refused",
                ])
                if is_network:
                    _remote_down_since = time.time()
                    print(f"  ⚠️ Remote ASR 不可用，回退到本地 whisper (将在{_REMOTE_RETRY_INTERVAL}s后重试远程)")
                else:
                    raise

    from faster_whisper import WhisperModel
    model_size = config.get("whisper_model", "base")  # use base for speed on CPU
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


def _transcribe_remote(audio_path: str, output_path: str, config: dict, diarize: bool = False) -> dict:
    """Send audio to remote Windows Worker for GPU-accelerated transcription.
    If diarize=True, uses FunASR /transcribe_diarize endpoint for speaker separation."""
    import requests

    remote_url = config.get("remote_asr_url", "http://100.109.52.75:8787")
    endpoint = "/transcribe_diarize" if diarize else "/transcribe"
    start = time.time()

    print(f"  📡 Remote {'ASR+Diarize' if diarize else 'ASR'}: {remote_url}{endpoint} ← {Path(audio_path).name}")

    # Create a session that fully bypasses proxy (including ALL_PROXY/SOCKS)
    session = requests.Session()
    session.trust_env = False  # ignore ALL_PROXY, HTTP_PROXY, etc.

    with open(audio_path, "rb") as f:
        resp = session.post(
            f"{remote_url}{endpoint}",
            files={"audio": (Path(audio_path).name, f)},
            params={"language": "zh"},
            timeout=(30, 600),  # (connect_timeout, read_timeout)
        )

    if resp.status_code != 200:
        raise RuntimeError(f"Remote ASR failed ({resp.status_code}): {resp.text[:200]}")

    data = resp.json()
    transcript = data.get("text", "")
    elapsed = time.time() - start

    Path(output_path).write_text(transcript, encoding="utf-8")

    print(f"  ✅ Remote ASR done: {data.get('duration_seconds', '?')}s video → {elapsed:.1f}s total")

    return {
        "duration_s": data.get("duration_seconds", 0),
        "language": data.get("language", "zh"),
        "confidence": data.get("language_probability", 0),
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
    parser.add_argument("--slug", type=str, default=None, help="覆盖输出目录 slug（默认从 query 自动生成）")
    parser.add_argument("--video-list", type=str, default=None, help="从 JSON 文件加载视频列表（跳过视频发现步骤）")
    parser.add_argument("--diarize", action="store_true", help="启用说话人分离（需要远程 Worker FunASR）")
    parser.add_argument("--dry-run", action="store_true", help="只显示计划，不实际下载")
    args = parser.parse_args()

    config = load_config()

    # Step 1: 定位博主 + 获取视频列表
    if args.video_list:
        # Load pre-built video list from JSON file
        video_list_path = Path(args.video_list)
        if not video_list_path.exists():
            print(f"❌ 视频列表文件不存在: {args.video_list}")
            sys.exit(1)
        videos = json.loads(video_list_path.read_text())[:args.count]
        mid = 0
        print(f"📋 从文件加载视频列表: {args.video_list} ({len(videos)} 个视频)")
    else:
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
            # YouTube: search by query directly (no UP主/channel lookup needed)
            print(f"  YouTube 搜索: {args.query}")
            videos = youtube_search_videos(args.query, count=args.count)
            mid = 0  # No mid for YouTube

    if not videos:
        print("❌ 未找到视频")
        sys.exit(1)

    slug = slugify(args.slug) if args.slug else slugify(args.query)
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

        # 跳过已有转录
        existing = list(transcript_dir.glob(f"{bvid}.*"))
        if existing:
            print(f"  ⏭️ 已有转录，跳过: {existing[0].name}")
            entry["status"] = "skipped"
            entry["transcript_path"] = str(existing[0])
            success_count += 1
            manifest["videos"].append(entry)
            continue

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
            meta = transcribe_audio(audio_path, transcript_path, config, diarize=args.diarize)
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
