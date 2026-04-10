# mentor-forge

**从真人视频中提取思维操作系统，变成你的 Claude Code 导师。**
**Extract thinking systems from real people's videos. Turn them into Claude Code mentors.**

> 女娲 lets you roleplay with AI characters. mentor-forge does high-fidelity voice + worldview retrieval from real people's videos and makes them debate your real problems. One is a costume, the other is thinking system extraction with anti-slop enforcement.
>
> *Honest caveat: this is not actually downloading someone's mind. It's extracting their expression DNA and decision heuristics with enough precision that the output passes blind A/B tests against generic AI.*

---

## What is this?

A set of [Claude Code Skills](https://docs.anthropic.com/en/docs/claude-code/skills) that turn real content creators into AI mentors you can argue with. Not character roleplay -- thinking system extraction with anti-slop enforcement. You feed it someone's videos, it extracts their mental models, decision heuristics, expression DNA, and internal contradictions, then generates a Skill that talks and reasons like them closely enough to pass blind A/B tests against generic AI output.

The killer feature: `/mentor-roundtable` -- put multiple mentors in a room and make them debate your problem. They don't just give different answers. They attack each other's entire worldview.

[![Roundtable demo preview](docs/demo/roundtable-demo-hero.png)](docs/demo/roundtable-demo.html)

> **[Live Demo (static HTML) -- open in browser](docs/demo/roundtable-demo.html)** · walkthrough of a real 3-mentor debate on 裸辞创业

## The Roundtable

You type: `/mentor-roundtable 我存了20万，老婆不支持，但我恨死现在的工作了。该不该裸辞去创业？`

What happens next:

### Round 1 -- Each mentor responds independently

**大冰:**
> 听我讲。你先别急着辞。你说存了20万，你一个月家庭开销多少？有没有房贷车贷？你老婆不支持——她不支持你辞职还是不支持你创业？这俩不是一件事。错了就错了呗，但你得先把数字算清楚......

**Dan Koe:**
> Here's what nobody tells you about quitting your job: the real question isn't whether to quit. It's whether you've already started building. 你说你恨你的工作 (you hate your job) -- okay, but what are you doing between 6pm and midnight? The one-person business (一人企业) starts while you still have a paycheck......

**HRBP喵教官:**
> 这个问题咱们必须得掰清楚一件事。你恨你的工作——是恨这个岗位，还是恨这个行业，还是你根本就还没到能判断好坏的层次？苗哥问你一个问题：你觉得你现在在 P 几？......

### Round 2 -- Mentors critique each other's frameworks

**大冰:**
> Dan Koe 说什么"the one-person business starts while you still have a paycheck"——你这个一人公司的理论，说白了就是让人当个体户。你知道个体户头三年的死亡率多高吗？......

**Dan Koe:**
> 大冰说 "先把20万守住" -- and I get the instinct to protect. But here's what's fundamentally wrong with that framework: it assumes the only risk is losing money. The actual risk is losing time......

**HRBP喵教官:**
> 我很理解大冰说的"先算清楚数字"，这个逻辑我认。但大冰，你每次都说"先解决生存"——你从来不给人一个判断标准，什么叫生存问题解决了？......

### Closing -- Each mentor asks you one question you can't dodge

> **大冰追问：** 你说存了20万。你老婆一个月花多少？你算过这20万够你们家撑几个月吗？算清楚了再来找冰哥。
>
> **Dan Koe asks:** You said you hate your job. But what have you built in the last 90 days outside of work? If the answer is nothing -- quitting isn't your problem. Starting is.
>
> **喵教官追问：** 你觉得你在 P 几？如果你连"为什么做"都说不出来，你现在的问题不是该不该裸辞，是该不该先搞清楚自己的能力在哪个层次。

Three mentors run as parallel agents. Each loads its own persona, beliefs, and fingerprints. They can't see each other in Round 1. In Round 2, they riff on each other's actual quotes. If a mentor says something that doesn't sound like them, you type `纠正 大冰: 他不会这么说` and the correction gets saved to `corrections.jsonl` for all future sessions.

---

## Available Mentors

| Mentor | Domain | Sources | Signature Move |
|--------|--------|---------|----------------|
| **大冰** | Life / relationships | 107 videos | Rapid-fire fact-finding: "你是干嘛的？收入多少？贷款多少？" then redefines your problem |
| **张雪峰** | College admissions | 36 videos | "你可拉倒吧" -- tells you exactly which majors to avoid and why |
| **HRBP喵教官** | Career / workplace | 30+ videos | Maps you onto Alibaba's P4-P11 competency ladder, then tells you what level you're actually at |
| **Steve Jobs** | Product thinking | 12 transcripts + 30 sources | "Start with the customer experience and work backwards to the technology" |
| **Elon Musk** | Engineering / first principles | 19 transcripts | Demolishes your assumptions: "What are the material constituents?" |
| **Dan Koe** | Creator economy | 10 videos | Reframes everything through the "one-person business" lens |
| **Naval Ravikant** | Wealth / philosophy | 10 podcasts | "Escape competition through authenticity. Productize yourself." |
| **Paul Graham** | Startups | 9 videos + 4 essays | "Make something people want. Do things that don't scale." |
| **李笑来** | Self-improvement | 4 transcripts + 3 books | "最小必要知识" -- minimum viable knowledge, then practice |
| **程前** | Interviewing / storytelling | 4 videos | Pulls out the life philosophy you didn't know you had |
| **罗翔** | Law / ethics | 4 videos | Uses 张三's absurd crimes to teach you about justice |
| **刘润** | Business strategy | 2 transcripts + training data | "雨季结束了" -- structural analysis of why your industry is dying |

---

## How It Works

### 1. Ingest

Download videos from Bilibili or YouTube. Extract subtitles where available, run Whisper ASR where not. Output: raw transcripts in `~/.mentors/transcripts/<slug>/`.

```
/mentor-ingest 大冰 --count 20
```

### 2. Analyze

Three-round LLM extraction. Round 1: pull quotes and opinions from each transcript. Round 2: analyze speaking style, sentence patterns, humor type, debate tactics. Round 3: cluster into mental models with limitations and internal contradictions. Output: `persona.md` + `beliefs.md` in `~/.mentors/profiles/<slug>/`.

```
/mentor-analyze da-bing
```

### 3. Create

Generate a Claude Code Skill from the profile. Includes fingerprints (phrases they always say), anti-fingerprints (phrases they never say), few-shot examples, agentic workflow, and emotion response matrix. Registers the Skill and runs a 3-question smoke test.

```
/mentor-create da-bing
```

### 4. Use

Talk to any mentor individually, or throw them all into the roundtable.

```
/mentor-da-bing 我25岁了感觉很迷茫
/mentor-roundtable 该不该裸辞去创业？
```

---

## Architecture

### Why 3 files beat a single prompt

Most AI character systems stuff everything into one system prompt. mentor-forge splits each mentor into three files with distinct roles, stored in the profiles directory:

```
~/.mentors/profiles/da-bing/
├── persona.md          # Identity, workflow, hard rules, expression DNA, few-shot examples
├── beliefs.md          # Mental models with LIMITATIONS and internal contradictions
├── fingerprints.json   # Signature phrases, sentence patterns, anti-fingerprints
└── corrections.jsonl   # User feedback loop (grows over time)
```

**persona.md** -- The operating system. How they think, how they respond to different emotional states, what they refuse to answer, their humor style, their debate tactics. Includes an agentic workflow (追问 → 重定义 → 判断 → 路径 → 收尾).

**beliefs.md** -- The worldview. Each mental model includes supporting evidence (direct quotes from transcripts), application rules, and critically: **limitations**. Real people have blind spots. 大冰's "先切入再说" works great for career pivots but badly for fields that require years of preparation. The model says so.

**fingerprints.json** -- The DNA test. Contains phrases the mentor always uses (`"错了就错了呗"`, `"不就行了嘛"`), sentence-level patterns, and anti-fingerprints: things they would **never** say (`"这是一个很好的问题"`, `"我理解你的感受"`). Anti-fingerprints are just as important as fingerprints -- they prevent the AI from defaulting to generic encouragement.

**corrections.jsonl** -- The feedback loop. Covered in detail below.

### Inlined vs dynamic loading (honest disclosure)

There are two paths that read the profile files, and they behave differently today:

- **Individual mentor Skills** (`mentor-da-bing/SKILL.md`, `mentor-paul-graham/SKILL.md`, etc.) currently **inline** the persona + beliefs + fingerprints content directly into the Skill file. This is deliberate: it makes each Skill copy-paste portable (you can drop `mentor-da-bing/` into someone else's `~/.claude/skills/` without also shipping `~/.mentors/profiles/`), and it avoids a file-read dependency on every activation. The tradeoff: when you edit `~/.mentors/profiles/da-bing/persona.md`, the inlined Skill does **not** automatically pick up the change — you have to re-run `/mentor-create da-bing` to regenerate. Inlined Skills can be regenerated dynamically from the profile at any time; the inline form is a build artifact, not a source of truth.
- **Roundtable** (`mentor-roundtable/SKILL.md`) uses the **dynamic** path. At runtime it reads persona.md + beliefs.md + fingerprints.json + corrections.jsonl straight from `~/.mentors/profiles/<slug>/` and injects them into each parallel agent's context. This is why edits to a profile take effect in the roundtable immediately but require a re-create for the individual Skill.

If you want all mentors to behave dynamically, you can regenerate any individual Skill to be a thin shim that reads from `~/.mentors/profiles/<slug>/`. The current inlined form is the default because it optimizes for shareability over live-edit feedback.

### How corrections.jsonl feeds back

`corrections.jsonl` is the only file in the profile that is written by the system at runtime. It's how user feedback actually changes mentor behavior.

**Format.** Append-only JSONL. One correction per line. Each line is a JSON object:

```json
{"ts": "2026-04-09T14:32:10Z", "type": "anti-fingerprint", "source": "roundtable-round2", "target": "大冰", "correction": "不要说'这是一个很好的问题'", "reason": "冰哥从来不客套，会直接追问事实"}
{"ts": "2026-04-09T14:45:02Z", "type": "tone", "source": "mentor-da-bing", "target": "大冰", "correction": "语气再糙一点，不要像客服", "reason": "用户反馈说当前回应像AI"}
```

Fields:
- `ts` — ISO timestamp
- `type` — one of `anti-fingerprint` / `fingerprint` / `tone` / `belief` / `workflow` / `other`
- `source` — which Skill surfaced the correction (`roundtable-round1`, `roundtable-round2`, `mentor-<slug>`)
- `target` — which mentor the correction applies to
- `correction` — the actual instruction, in the user's own words
- `reason` — why (optional but recommended)

**Read ordering.** When a mentor Skill activates (or when roundtable loads an agent), the context is assembled in this order:

1. persona.md
2. beliefs.md
3. fingerprints.json
4. **corrections.jsonl (appended LAST, so it has highest priority)**

Because corrections are appended last, they override anything earlier in the context that contradicts them. If `persona.md` says "大冰 uses gentle humor" and `corrections.jsonl` says "never soften criticism", the correction wins.

**Conflict resolution.** Latest wins. If two corrections contradict each other, the one with the later `ts` is the effective instruction. We don't delete old corrections — keeping them gives us an audit trail and lets us cluster them later.

**When corrections apply.** Immediately in the current session. The moment you type `纠正 大冰: 他不会这么说`, the correction is written to disk and will be loaded on the next mentor activation in the same session. There's no "retrain" step.

**Future work.** Once `corrections.jsonl` accumulates enough entries for a mentor, the plan is to cluster them (by `type` and by semantic similarity) and fold them back into `persona.md` / `fingerprints.json` as new anti-fingerprints or updated rules. That's not implemented yet — today, corrections live only in the JSONL and are loaded fresh on every activation.

### Roundtable architecture

The roundtable runs 6 parallel agents (3 in Round 1, 3 in Round 2) plus 1 closing pass. Each agent gets the full persona + beliefs + fingerprints + corrections for its mentor, loaded dynamically from `~/.mentors/profiles/<slug>/`. In Round 1, agents can't see each other. In Round 2, each agent gets all Round 1 responses but only plays one mentor. This prevents personality bleed while enabling genuine critique.

### Cost and time estimates

Rough numbers from real runs. Your mileage will vary with network, model, and video count.

**Roundtable execution (per call):**
- Wall clock: ~2-4 minutes (6 parallel Agent subagents + 1 closing pass)
- Input tokens: ~15K-25K (3 personas + 3 belief files + 3 fingerprint files + conversation history)
- Output tokens: ~3K-5K across all rounds
- Rough cost on Claude Opus: ~$0.10-0.20 per roundtable

**Forge pipeline (full `/mentor-forge <name>` run, ~10 videos):**
- Total wall clock: ~20-40 minutes end-to-end
  - **Ingest** (download + transcribe): 5-15 min. Depends on ASR backend — Apple Silicon local Whisper is ~10 min for 10 videos, an RTX 3060 remote worker is ~2 min, DashScope cloud ASR is somewhere in between.
  - **Analyze** (3-round LLM extraction of persona + beliefs + fingerprints): 10-15 min. This is the expensive step — each round processes all transcripts.
  - **Create** (SKILL.md generation + registration + 3-question smoke test): 2-5 min.
- LLM token cost for analyze+create on Opus: roughly $2-5 per mentor depending on transcript volume. More transcripts = better mentor but higher cost.

**Individual mentor call (e.g. `/mentor-da-bing ...`):**
- Wall clock: ~15-40 seconds for a single-turn response
- Tokens: ~5K-8K input + ~1K-2K output
- Cost: under $0.05 per call on Opus

---

## Quick Start

Requires [Claude Code](https://docs.anthropic.com/en/docs/claude-code) with Skills support.

```bash
# Clone the repo
git clone https://github.com/shallowhawk/mentor-forge.git ~/Personal/projects/mentor-forge

# Install dependencies (yt-dlp, whisper, etc.)
cd ~/Personal/projects/mentor-forge && pip install -r requirements.txt

# Forge a new mentor from scratch (downloads videos, transcribes, extracts, creates Skill)
/mentor-forge 张雪峰

# Or use the 12 pre-built mentors
/mentor-da-bing 我28岁负债30万该怎么办
/mentor-paul-graham I have a startup idea but no co-founder
/mentor-roundtable 该不该放弃大厂去创业？
```

To install just the pre-built mentor Skills (without the forge pipeline):

```bash
# Copy mentor profiles
cp -r mentors/profiles/* ~/.mentors/profiles/

# Copy Skills to your Claude Code skills directory
cp -r skills/mentor-* ~/.claude/skills/
```

---

## vs 女娲.skill

Honest comparison. Different tools for different jobs.

| Dimension | mentor-forge | 女娲.skill |
|-----------|-------------|------------|
| Data source | First-party video transcripts | WebSearch + training data |
| Architecture | 3 files (persona + beliefs + fingerprints) | Single SKILL.md |
| Mental models | With explicit limitations | Capabilities only |
| Internal contradictions | Modeled (real people are contradictory) | Not modeled |
| Anti-fingerprints | What they NEVER say | Not included |
| Feedback loop | corrections.jsonl evolves per session | Static |
| Multi-character debate | Roundtable with parallel agents | Not supported |
| Setup effort | Heavier (video download + ASR + extraction) | Lighter (WebSearch) |
| Best for | Deep thinking simulation, decision-making | Quick character interaction, creative writing |
| Coverage | 12 mentors (extensible) | Any public figure |

女娲 is faster to set up and covers more people. mentor-forge goes deeper on fewer people. If you want to ask "what would Elon think about my startup" once, use 女娲. If you want three mentors to spend 4 minutes dismantling your life choices with their actual frameworks, use the roundtable.

---

## Create Your Own Mentor

```
/mentor-forge <博主名称或UID>
```

The full pipeline takes 10-30 minutes depending on video count and ASR speed. It will:

1. Search for the creator on Bilibili/YouTube and confirm identity
2. Download top N videos (by views or recency)
3. Transcribe using subtitles (preferred) or Whisper ASR (fallback)
4. Run 3-round belief extraction across all transcripts
5. Generate persona.md, beliefs.md, fingerprints.json
6. Create and register a Claude Code Skill
7. Run a 3-question smoke test

You need at least 3 transcripts for a usable mentor. 10+ transcripts give noticeably better results -- more mental models, more reliable fingerprints, fewer hallucinated opinions.

---

## Remote GPU Worker (Optional)

Whisper ASR on Apple Silicon is slow. If you have a Windows machine with a GPU, you can offload transcription:

```bash
# On your Windows machine, follow the setup in:
docs/windows-worker-setup-prompt.md
```

Uses Tailscale for zero-config networking between Mac and Windows. The Mac sends audio files, the Windows GPU transcribes them, results sync back automatically.

---

## Project Structure

```
mentor-forge/
├── bin/
│   ├── ingest.py              # Video download + transcription
│   └── transcribe_cloud.py    # DashScope cloud ASR (WIP)
├── docs/
│   └── windows-worker-*.md    # Remote GPU worker setup
├── requirements.txt
└── CLAUDE.md

~/.mentors/
├── transcripts/<slug>/        # Raw transcripts per mentor
├── profiles/<slug>/           # Extracted profiles (persona + beliefs + fingerprints)
└── analysis/<slug>/           # Intermediate analysis artifacts

~/.claude/skills/
├── mentor-forge/              # One-command full pipeline
├── mentor-ingest/             # Video download + transcription
├── mentor-analyze/            # Belief extraction + style analysis
├── mentor-create/             # Skill generation
├── mentor-roundtable/         # Multi-mentor debate
├── mentor-list/               # Show all installed mentors
└── mentor-<slug>/             # Individual mentor Skills (x12)
```

---

## Limitations

- Requires Claude Code with Skills support. This is not a standalone app.
- Mentor accuracy depends on transcript quality and volume. 4 videos produce a usable but shallow mentor. 30+ videos produce a reliable one.
- ASR transcription can be slow without GPU acceleration.
- The roundtable currently uses 3 fixed mentors (大冰, Dan Koe, HRBP喵教官). Custom roundtable rosters are planned.
- Mentors simulate thinking patterns, not factual knowledge. Don't ask 罗翔 for actual legal advice.
- All mentor outputs include a disclaimer: opinions are AI simulations based on public video content, not the actual person's views.

## License

MIT

---

*以上观点基于博主公开视频内容的 AI 模拟，不代表博主本人立场。*
*All mentor outputs are AI simulations based on public video content and do not represent the views of the actual individuals.*
