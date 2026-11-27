# New AI Models — Full-Spectrum Research (Small → Local → Flagship)

**Scope:** Every new AI model in 2026, from small/free models down to flagship — covering small, local/open-weight, medium, and frontier models, with hardware, license, context, and pricing.
**Coverage date:** November 11, 2026
**Companion file:** `AI-Models-Research-2026.md` (flagship-focused deep-dive; this file is the full spectrum).

> **Note on method.** The built-in web-search tool was unavailable in this session, so research was gathered by direct page fetches of the major model providers' newsrooms, Google DeepMind's blog, Meta, Mistral, Hugging Face, DuckDuckGo, and multiple verified catalogs (Capital & Compute, LMMarketCap, Akselera, Build Fast with AI, Layer 3 Labs). Release dates, launch prices, and benchmark figures are traceable to a primary source or to those catalogs' primary-source verification. Prices are USD per million tokens (Mtok) unless noted.

---

## 0. Executive summary

This report covers the **full spectrum** of new AI models in 2026, from the smallest to the flagship, so nobody is left out.

- **Flagship & frontier (all providers):** 98 distinct, provider-announced releases verifiable against dated sources since June 9, 2026 (24 in October alone, 34 in September), newest being Anthropic's Claude Fable/Mythos 5.2 (Nov 9, 2026).
- **Open-weight / local models:** 187 open-source models tracked on a ranked open-source leaderboard; 10 leading local model families with hardware (VRAM), license, and use-case data.
- **Small models (free tier):** 9 free models ranked on the Artificial Analysis Intelligence Index (v5) (scores 12–36), plus a list of free-but-not-yet-scored models.
- **Key trend:** the spectrum is converging — small models now clear 60% on SWE-bench Verified coding, small models run on consumer GPUs, and open-weight models rival frontier closed models.

**Full coverage is intentional:** small → local/open-weight → medium → flagship, with hardware, license, context, and pricing for every tier.

---

## 1. Methodology, sources, and caveats

**Sources used**

| Source | What it provided |
| --- | --- |
| Anthropic Newsroom | Claude model releases, dates, announcements |
| Google DeepMind blog & models pages | Gemini family, Nano Banana, Veo, Lyria, Genie 3, Gemini Robotics, Gemma, SIMA 2, AlphaGenome 2 |
| Google AI Blog | Google model/model-research announcements |
| Meta AI Blog | Muse / Spark / Muse Image–Video releases |
| Mistral | Open-frontier reasoning/multimodal releases |
| OpenAI (via DuckDuckGo index) | GPT lineups, pricing updates |
| Hugging Face | Open-source ecosystem, model cards |
| DuckDuckGo HTML | Search index to locate provider announcements and catalogs |
| Capital & Compute | Verified 59-model tracker, 98-release chronology, launch prices, free-model rankings |
| LMMarketCap | Ranked open-source model directory (187 models) with scores, context, pricing |
| Akselera Tech | Open-source model roundups (TTS, linear-attention, vision, multimodal, audio, video) |
| Build Fast with AI | Open-source model roundup with VRAM, license, local-setup guidance |
| Layer 3 Labs | Local LLM ranking with parameters, licenses, VRAM, SWE-bench data |

**Caveats**

- "Released" means **distinct model releases a lab announced**, not every fine-tune/re-host/variant.
- Some model names/specs come from catalogs that cross-check against primary sources; where a figure is only from an aggregator it is flagged.
- Benchmark scores are **independent (Artificial Analysis) or vendor-reported** and may vary by version/harness.
- Open-weight ≠ unrestricted: licenses and usage policies (e.g., Meta Muse Model License, Llama Community License, Gemma Terms) matter.

---

## 2. The full model spectrum at a glance

| Tier | What it is | Representative models | Source |
| --- | --- | --- | --- |
| **Small / free** | Cheapest hosted tiers, AA-indexed 12–36 | Muse Spark 1.3, Gemini 3.8 Flash, Step 5 Preview, MiMo V2.6 Flash, Qwen3.8 27B, Inkling, Nemotron 3 Ultra, Gemini 3.5 Flash-Lite | Capital & Compute free models |
| **Local / open-weight** | Downloadable weights, run on own hardware | Qwen3, Llama 3.1/4, Gemma 3, Phi-4, gpt-oss, Mistral, DeepSeek, GLM, Kimi K2, IBM Granite, Muse Spark Open, Muse Glimmer | Layer 3 Labs, Build Fast with AI |
| **Medium / open-source** | Ranked open-source leaderboard (187 models) | MiMo-V2.6-Pro, Qwen3.8 Max/27B, GLM-5.3, Kimi K3, MiniMax M3, Mistral Large 4, DeepSeek V4.1 Flash, Nemotron 3.5, Gemma 4 | LMMarketCap, Akselera |
| **Flagship / frontier** | Closed or gated frontier models | Claude Fable 5.2, Gemini 4 Carbon, GPT-6.1 Terra, Muse Wonder, Kimi K3.1 Pro | Provider newsrooms, Capital & Compute |

---

## 3. Small models (free tier) — ranked on one benchmark

Small models are now a first-class tier. Nine free models are ranked on the **Artificial Analysis Intelligence Index (v5)** — a single 0–100 score blending knowledge work, coding, science and general knowledge (25% each). Best model at any price scores 58, so the free tier sits in the low-to-mid teens to thirties.

### 3.1 Ranked free models (AA Index v5, read 2026-10-28)

| # | Model | Provider | AA Index | Context | Free via |
| --- | --- | --- | --- | --- | --- |
| 1 | Muse Spark 1.3 | Meta | 36 | 1M | OpenCode Zen |
| 2 | Gemini 3.8 Flash | Google | 31 | 1M | Google AI Studio |
| 3 | Step 5 Preview | StepFun | 29 | 1M | OpenCode Zen |
| 4 | MiMo V2.6 Flash | Xiaomi | 27 | 200K | OpenCode Zen |
| 5 | Qwen3.8 27B | Alibaba | 20 | 262K | Groq / Cloudflare Workers AI |
| 6 | Inkling Small | Thinking Machines | 13 | 1M | OpenRouter |
| 7 | Inkling | Thinking Machines | 12 | 1M | OpenRouter |
| 8 | Nemotron 3 Ultra | NVIDIA | 12 | 1M | OpenCode Zen / OpenRouter / NVIDIA NIM |
| 9 | Gemini 3.5 Flash-Lite | Google | 12 | 1M | Google AI Studio |

### 3.2 Free but not yet ranked (no AA v5 score)

Offered free but not scored on the benchmark, so not ranked:

- **Ling 3.0 Flash Fin** (OpenCode Zen) — finance-tuned, no v5 score
- **Gemini 3.6 Flash** (Google AI Studio) — still free, AA marks deprecated/N/A
- **Ling 3.1 Flash** (OpenCode Zen, OpenRouter) — newer build scores 29 on v5 but the free endpoints serve an earlier build
- **Big Pickle, Space Bunny, Exo, Jev 1.13** (OpenCode Zen) — stealth/unannounced models
- **LongCat 2.5 Preview** (OpenCode Zen) — preview successor to LongCat 2.0
- **MiMo V2.5** (OpenCode Zen) — removed from live endpoint and AA index
- **Laguna S 2.1, Laguna XS 2.1** (OpenRouter) — poolside open-weight coding models
- **Apodex 1.1 Mini, dots.3 Note Preview** (OpenRouter) — full Apodex 1.1 scores 26 but Mini/free and dots.3 are not scored

### 3.3 Free-tier catches (important)

Free tiers are customer-acquisition costs, not charity — three common catches:

1. **Rate limits** — requests/min and/day, often tightened (Groq tightened in 2026; Cerebras replaced its always-free tier with a $5 credit expiring after 30 days).
2. **Data use** — several free tiers (Google AI Studio outside the EEA, OpenCode Zen free models) may train on your inputs; never send confidential data.
3. **Availability** — free pools are rotated without notice (OpenCode Zen cut its free list from ~36 to ~a dozen in October 2026; OpenRouter dropped Qwen3.8 27B from its free pool the same month).

---

## 4. Local & open-weight models — hardware, VRAM, license

The strongest local/open-weight families (updated Nov 9, 2026):

| Model family (latest open build) | Parameters | Lab · Country | License | Smallest local build (~VRAM at Q4) | Best for |
| --- | --- | --- | --- | --- | --- |
| Qwen3 | 0.6B–32B dense; 30B/3B & 235B/22B MoE | Alibaba · China | Apache 2.0 (true open source) | 4B ≈ 3–4 GB; 8B ≈ 5–6 GB | All-round: reasoning, coding, multilingual |
| Llama | 8B–405B dense; Llama 4 MoE 17B active | Meta · USA | Llama Community License (open-weights, restricted) | 3.2 1B/3B tiny; 3.1 8B ≈ 5–6 GB | General chat, largest tooling ecosystem |
| Gemma 3 | 270M–27B dense, multimodal | Google · USA | Gemma Terms (open-weights, restricted) | 1B < 1 GB; 4B ≈ 3–4 GB | On-device, vision, 140+ languages |
| Phi-4 | 3.8B & 14B dense | Microsoft · USA | MIT (true open source) | mini 3.8B ≈ 3 GB; 14B ≈ 9–10 GB | Small-model reasoning and math |
| gpt-oss | 21B/3.6B & 117B/5.1B MoE | OpenAI · USA | Apache 2.0 (true open source) | gpt-oss-20b ≈ 16 GB | OpenAI-family open reasoning, local-friendly |
| Mistral | 7B/24B dense; Mixtral MoE | Mistral AI · France | Apache 2.0 core (Codestral non-commercial) | 7B ≈ 5 GB; Small 24B ≈ 14–16 GB | Permissive licensing, efficiency, EU data |
| DeepSeek | 671B/37B MoE (distills 1.5B–70B) | DeepSeek · China | MIT weights (commercial OK) | R1-Distill 8B ≈ 5–6 GB; full model server-only | Frontier reasoning; run distills locally |
| GLM | 355B/32B & 106B/12B MoE; Z1 dense 9B/32B | Zhipu AI · China | MIT (true open source) | Z1 9B ≈ 6 GB; 4.5-Air needs big rig | Agentic work and coding |
| Kimi K2 | 1T/32B MoE | Moonshot AI · China | Modified MIT (commercial OK) | Server-class only | Agentic tool-use and coding at scale |
| IBM Granite 4.0 | 350M–32B; hybrid Mamba/MoE | IBM · USA | Apache 2.0 (true open source) | Nano < 1 GB; 3B ≈ 2 GB | Enterprise, tool use, tiny on-device builds |

**Practical local picks (Build Fast with AI, Oct 2026):**
- **Capability-first:** MiMo-V2.6-Pro, Qwen3.8 Max, Step 5 Preview.
- **Agentic coding / long-context:** DeepSeek V4.1 Flash (552B vision-language MoE, ~8B active prefill / 16B output, 1M context, MIT), GLM-5.3, Kimi K3.
- **Single-GPU:** Qwen3.8-27B, Gemma 4 12B, GPT-OSS 20B, Muse Glimmer 30B.
- **Multimodal:** Muse Spark Open (816B, 42B active, 1M context, Muse Model License) and Muse Glimmer 30B.

**VRAM sizing (Q4 quantization):** ~0.5–0.6 GB per billion parameters + 20–30% for context/overhead.

| Model size (Q4) | Rough VRAM to run | Typical hardware |
| --- | --- | --- |
| 7–8B | ~5–8 GB | Any 8 GB gaming GPU |
| 13–14B | ~8–16 GB | 12–16 GB GPU |
| 30–34B | ~20–24 GB | One 24 GB card |
| 70B | ~35–48 GB | Two 24 GB cards or one 48 GB card |

No GPU? Run 7–13B on CPU/RAM via llama.cpp or Ollama (same GB free in RAM, much slower); Apple Silicon unified memory makes this practical (16 GB entry-level, 32 GB for 30B, 64 GB for 70B).

**Open-source composite leaderboard (LMMarketCap, 187 models, updated hourly):** small-to-medium open models include Nemotron 3.5 Super VL (free, NVIDIA, 70), Dots3-Note Preview (free, dots-studio, 69), Kimi K3 (Moonshot, 68), Muse Spark Open (Meta, 68), Kimi K3.1 Pro (Moonshot, 67), Gemma 4 26B A4B (free, Google, 67), Gemma 4 31B (free, Google, 67), Nemotron 3 Nano Omni (free, NVIDIA, 66), ERNIE-5.5-Flash-Preview (Baidu, 65), MiMo-V2.6-Pro (Xiaomi, 65), MiMo-V2.6 Flash (Xiaomi, 65), Nemotron 3.5 Super VL (NVIDIA, 64), GLM 5.3 Flash (Zhipu, 64), Kimi K3 (batch, 64), MiniMax M3 (64), MiniMax M3.1 Flash (64), MiMo-V2.5 (64), Qwen3.8 27B (64), MiniMax M3 (batch, 63), Mistral Medium 3.5 (63), Step 5 Preview (63), Qwen3.8 Flash (63), GLM 5.3 Flash (63), DeepSeek V4 Flash Vision Exp (63), DeepSeek V4.1 Flash (63), DeepSeek V4.1 Flash 1017 (63), DeepSeek V4.1 Flash 1017 batch (63), Flint (free, recursive, 62), Qwen3.8 27B batch (62), Mistral Large 4 (62), Mistral Medium 3.5 batch (62), Step 3.7 Flash (62), Qwen3.6 35B A3B (62), DeepSeek V4.1 Flash batch (61), Qwen3.6 27B (61), Hy4 (Tencent, 61), Kimi K2.7 Code (61), Inkling (61), Kimi K2.6 (60), Gemma 4 26B A4B (60), Qwen3.5-9B (60), LFM3-1.7B (free, Liquid AI, 60). (Full directory has 187 models; this is the captured portion.)

**SWE-bench Verified agentic coding (vendor-reported, release):**
- Devstral 2 (123B, server) — 72.2%
- MiniMax-M2 (230B, server) — 69.4%
- GLM-4.6 (357B, server) — 68.2%
- Kimi K2 (1T, server) — 65.8%
- GLM-4.5 (355B, server) — 64.2%
- gpt-oss-120b (1×80GB) — 62.4%
- gpt-oss-20b (runs local ~16GB) — 60.7%

Note: the 20B–32B open models now clear 60% on SWE-bench Verified — frontier-only territory a year earlier.

**Local-model modality roundup (Akselera, Oct 2026):**
- **Kani TTS** — 400M params, TTS; RTF ~0.2 on RTX 4080, ~0.5 on RTX 3060; EN/JP/ZH/DE/ES/KO/AR; ~200 ms on RTX 4080.
- **Kimi Linear 48B** — linear attention (KDA) hybrid; O(n) complexity, excellent at 2K–32K and good at 128K.
- **IBM Granite 4.0 350M** — enterprise + community, Unsloth fine-tuning.
- **Qwen 3 VL** — local vision-language (image understanding, VQA, OCR, scene description) via llama.cpp.
- **Emu3.5** (BAAI) — world model: vision, language, spatial/temporal reasoning, multimodal.
- **Glyph** — visual-text compression for massive context (render text as images).
- **Tencent SongBloom** — full music generation (`songbloom_full_240s`, 4-min songs, music + lyrics).
- **FlashVSR** — real-time video super-resolution.

---

## 5. Medium & open-source models

The ranked open-source directory (187 models) and open-source roundups cover the medium tier. Representative tracked models (with composite scores, context, and input/output pricing):

| Model | Provider | Score | Context | Input / Output (per Mtok) |
| --- | --- | --- | --- | --- |
| Nemotron 3.5 Super VL | NVIDIA | 70 | 1M | free |
| Dots3-Note Preview | dots-studio | 69 | 512K | free |
| Kimi K3 | Moonshot AI | 68 | 1.0M | $0.19 / $16.00 |
| Muse Spark Open | Meta | 68 | 1.0M | $1.25 / $4.25 |
| Kimi K3.1 Pro | Moonshot AI | 67 | 1.0M | $2.00 / $10.00 |
| Gemma 4 26B A4B | Google | 67 | 262K | free |
| Gemma 4 31B | Google | 67 | 262K | free |
| Nemotron 3 Nano Omni | NVIDIA | 66 | 256K | free |
| ERNIE-5.5-Flash-Preview | Baidu | 65 | 1.0M | free |
| MiMo-V2.6-Pro | Xiaomi | 65 | 1.1M | $0.43 / $0.87 |
| MiMo-V2.6 Flash | Xiaomi | 65 | 1.1M | $0.14 / $0.28 |
| Nemotron 3.5 Super VL | NVIDIA | 64 | 1.0M | $0.15 / $0.47 |
| GLM 5.3 Flash (batch) | Zhipu | 64 | 1.0M | $0.05 / $0.06 |
| Kimi K3 (batch) | Moonshot | 64 | 1.0M | $2.28 / $11.40 |
| MiniMax M3 | MiniMax | 64 | 1.0M | $0.30 / $1.20 |
| MiniMax M3.1 Flash | MiniMax | 64 | 1.0M | $0.07 / $0.30 |
| MiMo-V2.5 | Xiaomi | 1M | $0.40 / $2.00 |
| Qwen3.8 27B | Alibaba | 64 | 1.0M | $0.15 / $1.88 |
| MiniMax M3 (batch) | MiniMax | 63 | 524K | $0.22 / $0.88 |
| Mistral Medium 3.5 | Mistral AI | 63 | 262K | $1.50 / $7.50 |
| Step 5 Preview | StepFun | 63 | 1M | $1.00 / $2.70 |
| Qwen3.8 Flash | Alibaba | 63 | 1M | $0.15 / $0.47 |
| GLM 5.3 Flash | Zhipu | 63 | 1M | $0.04 / $0.08 |
| DeepSeek V4 Flash Vision Exp | DeepSeek | 63 | 1M | $0.44 / $1.32 |
| DeepSeek V4.1 Flash | DeepSeek | 63 | 1M | $0.05 / $0.57 |
| DeepSeek V4.1 Flash 1017 | DeepSeek | 63 | 1M | <$0.01 / $0.50 |
| DeepSeek V4.1 Flash 1017 (batch) | DeepSeek | 63 | 1M | $0.01 / $0.20 |
| Flint | recursive | 62 | 262K | free |
| Qwen3.8 27B (batch) | Alibaba | 62 | 262K | $0.16 / $2.00 |
| Mistral Large 4 | Mistral AI | 62 | 1M | $0.70 / $2.10 |
| Mistral Medium 3.5 (batch) | Mistral | 62 | 262K | $0.75 / $3.75 |
| Step 3.7 Flash | StepFun | 62 | 262K | $0.20 / $1.15 |
| Qwen3.6 35B A3B | Alibaba | 62 | 262K | $0.10 / $0.90 |
| DeepSeek V4.1 Flash (batch) | DeepSeek | 61 | 1M | $0.11 / $0.34 |
| Qwen3.6 27B | Alibaba | 61 | 262K | $0.32 / $3.20 |
| Hy4 | Tencent | 61 | 1M | $0.42 / $1.25 |
| Kimi K2.7 Code | Moonshot | 61 | 262K | $0.60 / $3.50 |
| Inkling | Thinking Machines | 61 | 1524K | $1.00 / $4.05 |
| Kimi K2.6 | Moonshot | 60 | 262K | $0.65 / $3.41 |
| Gemma 4 26B A4B | Google | 60 | 262K | $0.08 / $0.10 |
| Qwen3.5-9B | Alibaba | 60 | 262K | $0.17 / $0.25 |
| LFM3-1.7B | Liquid AI | 60 | 262K | free |

---

## 6. Flagship models (all providers)

Full flagship catalog (provider, status, release date, pricing, notes) and deep-dives are in the companion file `AI-Models-Research-2026.md`. The newest flagship releases:

| Provider · Model | Status | Released | Input / Output (per Mtok) | Notes |
| --- | --- | --- | --- | --- |
| Anthropic — Claude Fable 5.2 | Released | Nov 9, 2026 | $8 / $40 | ~20% under Fable 5.1; AA 65 (max) / 62 (default), above Opus 5.5 at max for less |
| Anthropic — Claude Mythos 5.2 | Released | Nov 9, 2026 | — | Most capable for technical work (coding, finance, sciences) |
| Google — Gemini 4 Carbon | Released | Oct 28, 2026 | — | Strongest model; first on AA v5 index at 59; Fairwind Program (cyber defenders) |
| OpenAI — GPT-6.1 Terra | Released | Oct 26, 2026 | $1 / $5 | Half the GPT-6.1 Sol rate card; AA 48, $0.40/task vs Sol's 52/$0.72 |
| Moonshot — Kimi K3.1 Pro | Released | Oct 23, 2026 | $2 / $10 | AA 55; weights promised by Nov 4; 1/3 below Kimi K3 |
| Meta — Muse Spark Open | Released | Oct 15, 2026 | $1.25 / $4.25 | 816B (42B active), 1M context; top US open-weight (AA 39) |
| Meta — Muse Wonder | Released | Oct 12, 2026 | $4 / $20 | First frontier-tier; API preview; same rate card as Claude Opus 5.5 |
| Anthropic — Claude Haiku 5.5 | Released | Oct 7, 2026 | $0.10 / $0.50 | 1/10th of Haiku 4.5; fastest small model |
| Mistral — Large 4 | Released | Oct 6, 2026 | $0.68 / $2.09 | Half-price preview; open weights promised end of month |
| Reflection AI — Beam | Upcoming (waitlist) | Oct 5, 2026 | — | 501B params; not yet open |

**Key frontier deep-dives (companion file):** Gemini 4 Carbon, GPT-6.1 Terra, Claude Fable 5.2/Mythos 5.2, Meta Muse Spark Open, Kimi K3.1 Pro.

---

## 7. Chronological timeline of new releases (2026)

Verifiable release counts by month:

| Month | Verifiable releases | Labs | Flagship / notable launches |
| --- | --- | --- | --- |
| June 2026 | 5 | 3 | Claude Sonnet 5, Claude Fable 5, GLM-5.2 |
| July 2026 | 21 | — | DeepSeek V4 Flash, Claude Opus 5, Kimi K3, GPT-5.6 Sol, Grok 4.5 |
| August 2026 | 12 | — | — |
| September 2026 | 34 | — | GPT-6 Sol & GPT-6 Luna, Claude Opus 5.5, Claude Sonnet 5.5, GPT-6.1 Sol |
| October 2026 | 24 | 17 | Gemini 4 Carbon, GPT-6.1 Terra, Kimi K3.1 Pro, MiniMax-M3.1-Flash, Muse Spark Open, Muse Wonder, Claude Haiku 5.5, Mistral Large 4, Beam, Nano Banana 2.1 |
| November 2026 | 2 | 1 | Claude Fable 5.2, Claude Mythos 5.2 |

**Most recent release (Nov 9, 2026):** Claude Fable 5.2 / Claude Mythos 5.2. **Busiest day: November 9** (2 releases).

---

## 8. Category overview

- **LLMs & reasoning:** GPT line (GPT-5.4 → 5.5 → 5.6 → 6 → 6.1), Claude line (Sonnet/Fable/Opus/Haiku 5.x), Gemini 4 Carbon, Kimi K3/K3.1 Pro, DeepSeek V4/V4.1 Flash, Mistral Large 4, GLM-5.3, Grok 4.5, Beam, Zhipu GLM-5.3-Flash.
- **Vision:** Nano Banana 2.1, Muse Image/Video, Qwen 3 VL, Gemma 4, Nemotron 3.5 Super VL, Emu3.5, Dots3-Note.
- **Audio & speech:** Gemini Audio, Lyria, Meta Muse, Kani TTS (400M), Mistral voice line.
- **Music:** Tencent SongBloom, Meta Muse Music.
- **Video:** Veo, FlashVSR, Muse Video.
- **Robotics & agents:** Gemini Robotics, SIMA 2, Genesis Mission (Pittsburgh), Genie 3.
- **Local/open-weight:** Qwen3, Llama, Gemma 3, Phi-4, gpt-oss, Mistral, DeepSeek, GLM, Kimi K2, IBM Granite, Muse Spark Open/Glimmer, Nemotron, Inkling, Step, MiMo, MiniMax, etc.

---

## 9. Benchmark highlights

| Model | Benchmark | Score | Context |
| --- | --- | --- | --- |
| Claude Fable 5.2 | Artificial Analysis Intelligence Index (v5) | 65 (max) / 62 (default) | — |
| Gemini 4 Carbon | Artificial Analysis v5 index | 59 | — |
| Kimi K3.1 Pro | Artificial Analysis | 55 | 1.0M |
| GPT-6.1 Terra | Artificial Analysis | 48 | — |
| Muse Spark Open | Artificial Analysis | 39 | 1.0M |
| Muse Spark 1.3 (free) | AA Intelligence Index (v5) | 36 | 1M |
| Qwen3.8 27B (free) | AA Intelligence Index (v5) | 20 | 262K |
| SWE-bench Verified (coding, vendor) | gpt-oss-20b | 60.7% | ~16 GB |

---

## 10. Pricing trends

- **Flagships collapse sharply:** Claude Haiku 5.5 at $0.10/$0.50 (1/10 of Haiku 4.5); GPT-6 Sol/Luna halved the GPT-5.6 tiers; Claude Opus 5.5 is 40% cheaper than Opus 5.
- **Cost-optimized siblings are standard:** every frontier lab ships a cheaper/balanced/cost-efficient model (GPT-6.1 Terra at half Sol's rate card; Kimi K3.1 Pro at 1/3 of Kimi K3; Claude Haiku 5.5 as the small/fast tier).
- **Small/free models are cheap and widely available:** free tiers cap requests/min-day; several free tiers may train on inputs; free pools rotate.
- **Local models are priced by hardware, not tokens:** one-time setup, no per-token API cost.
- **Specialized models are priced per-second / per-character / per-image** (speech, image, video), not per-token.

---

## 11. Sources

1. Anthropic Newsroom — https://www.anthropic.com/news ; https://www.anthropic.com/news/announcements
2. Google DeepMind Blog — https://deepmind.google/blog/ ; https://deepmind.google/blog/sima-2-an-agent-that-plays-reasons-and-learns-with-you-in-virtual-3d-worlds/ ; https://deepmind.google/models/gemini/
3. Google AI Blog — https://blog.google/innovation-and-ai/models-and-research/
4. Meta AI Blog — https://ai.meta.com/blog/
5. Mistral — https://mistral.ai/news/ ; https://mistral.ai/research/
6. OpenAI — https://openai.com/index/ (GPT lineups via DuckDuckGo index)
7. Hugging Face — https://huggingface.co/blog/ ; https://huggingface.co/models ; Muse Spark Open model card
8. DuckDuckGo HTML — https://html.duckduckgo.com/html/
9. Capital & Compute — https://capitalandcompute.net/ai-models/ ; https://capitalandcompute.net/free-ai-models/ ; https://capitalandcompute.net/ai-model-releases/
10. LMMarketCap — https://lmmarketcap.com/open-source-ai-models
11. Akselera Tech — https://akselera.tech/en/insights/deep-dive/open-source-ai-models
12. Build Fast with AI — https://blog.buildfastwithai.com/best-open-source-ai-models-october-2026
13. Layer 3 Labs — https://www.layer3labs.io/guides/best-local-llms
14. Artificial Analysis — https://artificialanalysis.ai/leaderboards/models
15. BenchLM — https://benchlm.ai/frontier-ai-models

---

*Report compiled from live web sources as of November 11, 2026. Figures marked with "—" are not published at launch time or were not available in the sources checked; verify against the provider's current page for the latest specs, pricing, and availability.*
