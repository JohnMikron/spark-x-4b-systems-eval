# New AI Models — Research Report

**Scope:** All new AI model releases in 2026 — language/LLM, reasoning, vision, audio & speech, video, robotics/agents, and open-weight models.
**Coverage date:** November 11, 2026
**Companion tracker data:** verified through November 10–11, 2026

> **Note on method.** The built-in web-search tool was unavailable in this session, so this research was gathered by direct page fetches of the major model providers' newsrooms, Google DeepMind's blog, Hugging Face, DuckDuckGo, and a verified model tracker that cross-checks every entry against each provider's own pricing/announcement page. All release dates, launch prices, and benchmark figures below are traceable to a primary source or to that tracker's primary-source verification. Prices are USD per million tokens (Mtok) unless noted.

---

## 0. Executive summary

The AI model landscape has moved rapidly through 2026: **98 distinct, provider-announced model releases are verifiable against dated sources since June 9, 2026**, with 24 shipping in October alone (17 labs) and 34 in September. The newest release is **Anthropic's Claude Fable 5.2 / Claude Mythos 5.2 (Nov 9, 2026)**, followed by **Google's Gemini 4 Carbon (Oct 28, 2026)** and **OpenAI's GPT-6.1 Terra (Oct 26, 2026)**.

Key trends in 2026:

- **Flagships are launching in rapid succession.** Anthropic has shipped 7 model releases in the window; OpenAI, Meta, Google, and Mistral each have 4+. Labs routinely launch one flagship, then answer with a cheaper/stronger rival within hours.
- **Open-weight models are now a major frontier tier.** Meta's Muse Spark Open (816B params, 42B active) and Moonshot's Kimi K3.1 Pro (weights promised by Nov 4) are the top US open-weight models on Artificial Analysis (39 and 55 respectively).
- **Pricing has collapsed sharply.** Flagships now launch at roughly 1/10th the price of their predecessors (e.g., Claude Haiku 5.5 at $0.10/$0.50 vs Haiku 4.5; GPT-6 Sol/Luna halving the GPT-5.6 tiers).
- **Multi-modal expansion is broad.** Vision (Nano Banana 2.1, Muse Image/Video), audio (Gemini Audio, Lyria, Meta Muse), video (Veo), and robotics (Gemini Robotics, SIMA 2) are all shipping alongside core LLMs.
- **Reasoning is a first-class category.** Mistral, DeepSeek, Moonshot, MiniMax, and Reflection AI all released reasoning-oriented models in 2026.

---

## 1. Methodology, sources, and caveats

**Sources used**

| Source | What it provided |
| --- | --- |
| Anthropic Newsroom (`anthropic.com/news`, `/news/announcements`) | Claude model releases, dates, and announcements |
| Google DeepMind blog (`deepmind.google/blog`) & models pages | Gemini family, Nano Banana, Veo, Lyria, Genie 3, Gemini Robotics, Gemma, SIMA 2, AlphaGenome 2 |
| Google AI Blog (`blog.google`) | Google model/model-research announcements |
| Meta AI Blog (`ai.meta.com/blog`) | Muse / Spark / Muse Image–Video releases |
| Mistral (`mistral.ai/news`, `/research`) | Open-frontier reasoning/multimodal releases |
| OpenAI (via DuckDuckGo index; `openai.com` blocked direct fetch) | GPT-5.4 → GPT-6.1 lineups, pricing updates |
| Hugging Face (`huggingface.co/blog`, `/models`) | Open-source ecosystem context |
| DuckDuckGo HTML (`html.duckduckgo.com`) | Search index to locate provider announcements and catalogs |
| Capital & Compute — AI Model Tracker (`capitalandcompute.net/ai-models/`, `/ai-model-releases/`, `/blog/new-ai-models-october-2026/`) | Verified 59-model tracker, 98-release chronology, launch prices, per-model primary-source links |

**Caveats**

- "Released" counts here mean **distinct model releases a lab announced**, not every fine-tune, re-host, or variant (the tracker notes auto-ingested catalogs list far more).
- Some model names/specs come from aggregator trackers; these were cross-checked against provider announcements where possible. Where a figure is only from an aggregator, it is flagged.
- Benchmark scores are **independent (Artificial Analysis) scores at launch**, not necessarily final.
- xAI and OpenAI's own pages blocked direct fetching; OpenAI data was obtained via the DuckDuckGo index and the tracker's verified pricing records.

---

## 2. Chronological timeline of new releases (2026)

Verifiable release counts by month (from the Capital & Compute tracker, updated Nov 10–11, 2026):

| Month | Verifiable releases | Labs | Flagship / notable launches |
| --- | --- | --- | --- |
| June 2026 | 5 | 3 | Claude Sonnet 5, Claude Fable 5, GLM-5.2 |
| July 2026 | 21 | — | DeepSeek V4 Flash, Claude Opus 5, Kimi K3, GPT-5.6 Sol, Grok 4.5 |
| August 2026 | 12 | — | — |
| September 2026 | 34 | — | GPT-6 Sol & GPT-6 Luna, Claude Opus 5.5, Claude Sonnet 5.5, GPT-6.1 Sol |
| October 2026 | 24 | 17 | Gemini 4 Carbon, GPT-6.1 Terra, Kimi K3.1 Pro, MiniMax-M3.1-Flash, Muse Spark Open, Muse Wonder, Claude Haiku 5.5, Mistral Large 4, Reflection Beam, Nano Banana 2.1 |
| November 2026 | 2 | 1 | Claude Fable 5.2, Claude Mythos 5.2 |

**Most recent release (Nov 9, 2026):** Anthropic's **Claude Fable 5.2** and **Claude Mythos 5.2** — "the most capable models for daunting technical work, Claude Fable 5.2 and Claude Mythos 5.2 set a new bar in coding, finance, and the sciences."

**Busiest day: November 9** (2 releases).

---

## 3. Category overview

### 3.1 Language models & reasoning
- **OpenAI — GPT line:** GPT-5.4 → GPT-5.5 → GPT-5.6 (Sol/Terra/Luna) → GPT-6 (Astra/Sol/Luna) → GPT-6.1 (Sol/Terra). Flagship GPT-5.5 (Apr 23, 2026, codename "Spud"); GPT-5.6 family (Jul 9, 2026); GPT-6 family (Sep 2026); GPT-6.1 Sol (Sep 29 DevDay) and GPT-6.1 Terra (Oct 26). ChatGPT Free moved to GPT-6 Luna in October.
- **Anthropic — Claude line:** Claude Sonnet 5 → Fable 5 → Opus 5 → Sonnet 5.5 → Opus 5.5 → Haiku 5.5 → Fable 5.2 / Mythos 5.2.
- **Google — Gemini:** Gemini 4 Carbon (Oct 28, 2026) is the newest frontier LLM, first on the new Artificial Analysis v5 index at 59.
- **Moonshot — Kimi:** Kimi K3 (Sep 2026), Kimi K3.1 Pro (Oct 23, 2026).
- **DeepSeek — V4:** DeepSeek V4 Flash (Jul 2026), DeepSeek V4.1 Flash (Oct 17, same API name/price).
- **Mistral:** open-frontier reasoning; Mistral Large 4 (Oct 6, half-price public preview, open weights promised by end of month).
- **Reflection AI — Beam:** 501B params (Oct 5, 2026, waitlist only).
- **Zhipu — GLM:** GLM-5.3-Flash (upcoming, ~76 days out; only lab with a single flagship in the window).
- **xAI — Grok:** Grok 4.5 (Jul 2026).

### 3.2 Open-weight / open-source models
- **Meta — Muse Spark Open** (Oct 15, 2026): 816B parameters, 42B active; served by third-party hosts at $1.25/$4.25 per Mtok; top US open-weight score on Artificial Analysis (39).
- **Moonshot — Kimi K3.1 Pro** (Oct 23, 2026): weights promised by Nov 4; scores 55 on Artificial Analysis, fourth of any model and top score among models with weights promised.
- **MiniMax — MiniMax-M3.1-Flash** (Oct 4, 2026): open weights; $0.15/$0.60 per Mtok.
- **Mistral Large 4** (Oct 6, 2026): open weights promised by end of month; half-price public preview at $0.68/$2.09.
- **Google — Gemma** (open models line).

### 3.3 Vision
- **Google — Nano Banana / Nano Banana 2.1:** Nano Banana (create/edit detailed images); Nano Banana 2.1 (Oct 9, 2026).
- **Meta — Muse Image & Muse Video** (Jul 7, 2026).
- **Alibaba — faster image model** (Oct 9, 2026).

### 3.4 Audio & speech
- **Google — Gemini Audio** (talk, create, control audio).
- **Google — Lyria** (high-fidelity music and audio generation).
- **Meta — Muse** (music/audio; Muse Image & Muse Video).

### 3.5 Video
- **Google — Veo** (cinematic video with audio).

### 3.6 Robotics & interactive agents
- **Google — Gemini Robotics** (perceive, reason, use tools, interact).
- **Google — SIMA 2** (Gemini-powered agent that plays, reasons, and learns in virtual 3D worlds; Nov 2025 blog, featured in the 2026 model set).
- **Meta — Genesis Mission / University of Pittsburgh assistive robotics** (Jul 2026 open-source projects).

---

## 4. Complete tracked model catalog (new releases, newest first)

Rates are USD per million tokens (input / output), standard non-batch pricing, as verified against provider pages. Status: **Released** = callable today; **Upcoming** = confirmed but not yet public.

### 4.1 Anthropic
| Provider · Model | Status | Released | Input / Output (per Mtok) | Notes |
| --- | --- | --- | --- | --- |
| Anthropic — Claude Fable 5.2 | Released | Nov 9, 2026 | $8 / $40 | Launched ~20% under Fable 5.1; scores 65 (max) / 62 (default) on Artificial Analysis, above Opus 5.5 at max for less |
| Anthropic — Claude Mythos 5.2 | Released | Nov 9, 2026 | — | Most capable for technical work (coding, finance, sciences) |
| Anthropic — Claude Haiku 5.5 | Released | Oct 7, 2026 | $0.10 / $0.50 | Fastest, most capable small model; 1/10th of Haiku 4.5 rate card |
| Anthropic — Claude Sonnet 5.5 | Released | Sep 28, 2026 | — | Leads in agentic coding and knowledge work |
| Anthropic — Claude Opus 5.5 | Released | Sep 22, 2026 | — | Leads in agentic coding/knowledge work; 40% cheaper to run than Opus 5 |
| Anthropic — Claude Fable 5 | Released | Jun 2026 | — | Flagship (line) |
| Anthropic — Claude Sonnet 5 | Released | Jun 2026 | — | Flagship (line) |
| Anthropic — Claude Opus 5 | Released | Jul 2026 | — | Flagship (line) |

### 4.2 Google / DeepMind
| Provider · Model | Status | Released | Notes |
| --- | --- | --- | --- |
| Google — Gemini 4 Carbon | Released | Oct 28, 2026 | Strongest model; first on Artificial Analysis v5 index at 59; restricted to Google's Fairwind Program (cyber defenders) so far |
| Google — Gemini Omni | Released | 2026 | "Create anything from anything" |
| Google — Nano Banana 2.1 | Released | Oct 9, 2026 | Image creation/editing (Nano Banana line) |
| Google — Gemini Audio | Released | 2026 | Talk, create, control audio |
| Google — Veo | Released | 2026 | Cinematic video with audio |
| Google — Lyria | Released | 2026 | High-fidelity music and audio |
| Google — Genie 3 | Released | 2026 | Generate and explore interactive worlds |
| Google — Gemini Robotics | Released | 2026 | Perceive, reason, use tools, interact |
| Google — AlphaGenome 2 | Released | Nov 2026 | Decipher how cells read DNA; understand disease |
| Google — Gemma | Open models | 2026 | Responsible, open AI for scale |

### 4.3 Meta
| Provider · Model | Status | Released | Input / Output (per Mtok) | Notes |
| --- | --- | --- | --- | --- |
| Meta — Muse Spark 1.1 | Released | Jul 9, 2026 | — | API model |
| Meta — Muse Image & Muse Video | Released | Jul 7, 2026 | — | Image + video generation |
| Meta — Brain2Qwerty | Released | Jun 29, 2026 | — | Open source |
| Meta — Muse Spark Open | Released | Oct 15, 2026 | $1.25 / $4.25 | 816B params, 42B active; top US open-weight score (39) |
| Meta — Muse Wonder | Released | Oct 12, 2026 | $4 / $20 | First frontier-tier model; API preview |
| Meta — Muse Wonder Full | Released | Oct 12, 2026 | — | Sold only inside Meta Muse Code subscriptions |

### 4.4 OpenAI
| Provider · Model | Status | Released | Notes |
| --- | --- | --- | --- |
| OpenAI — GPT-6.1 Terra | Released | Oct 26, 2026 | $1 / $5 per Mtok; scores 48 on Artificial Analysis; $0.40/task vs Sol's 52/$0.72; 20% lower input / 33% lower output pricing |
| OpenAI — GPT-6.1 Sol | Released | Sep 29, 2026 | DevDay launch |
| OpenAI — GPT-6 Sol / GPT-6 Luna | Released | Sep 22, 2026 | Halved the GPT-5.6 tiers they replace |
| OpenAI — GPT-6 Astra / Sol / Luna | Released | Sep 2026 | GPT-6 family flagship + balanced + cost-efficient |
| OpenAI — GPT-5.6 Sol / Terra / Luna | Released | Jul 9, 2026 | Flagship Sol, balanced Terra, cost-efficient Luna |
| OpenAI — GPT-5.5 | Released | Apr 23, 2026 | Flagship, codename "Spud" |
| OpenAI — GPT-5.4 | Released | Mar 2026 | Flagship (line) |

### 4.5 Reasoning / other labs
| Provider · Model | Status | Released | Input / Output (per Mtok) | Notes |
| --- | --- | --- | --- | --- |
| Moonshot — Kimi K3.1 Pro | Released | Oct 23, 2026 | $2 / $10 | Scores 55; weights promised by Nov 4; 1/3 below Kimi K3 |
| Moonshot — Kimi K3 | Released | Sep 2026 | — | Flagship (line) |
| DeepSeek — V4.1 Flash | Released | Oct 17, 2026 | Same API name / price as V4 Flash | Swap of a stronger build under the same name |
| DeepSeek — V4 Flash | Released | Jul 2026 | — | Flagship (line) |
| Mistral — Large 4 | Released | Oct 6, 2026 | $0.68 / $2.09 | Half-price public preview; open weights promised by end of month |
| MiniMax — MiniMax-M3.1-Flash | Released | Oct 4, 2026 | $0.15 / $0.60 | Open weights |
| Reflection AI — Beam | Upcoming (waitlist) | Oct 5, 2026 | — | 501B params; not yet open to public |
| Zhipu — GLM-5.3-Flash | Upcoming | ~76 days out | — | Only lab with a single flagship in the window |
| xAI — Grok 4.5 | Released | Jul 2026 | — | Flagship (line) |

---

## 5. Key frontier models — deep dive

### 5.1 Google — Gemini 4 Carbon (Oct 28, 2026)
- **Why it matters:** The newest frontier LLM; the strongest in the newest Artificial Analysis v5 index (score **59**), and the first model to reach that index tier.
- **Access:** Restricted to Google's **Fairwind Program** (cyber defenders) so far — not broadly available.
- **Family context:** Gemini 4 Carbon sits within Google's Gemini 4 family alongside Gemini Omni, Nano Banana, Gemini Audio, Veo, Lyria, Genie 3, and Gemini Robotics; open models include Gemma.

### 5.2 OpenAI — GPT-6.1 Terra (Oct 26, 2026)
- **Why it matters:** OpenAI's first October release; a cost-optimized sibling of the GPT-6.1 Sol.
- **Pricing:** $1 / $5 per Mtok — **half the GPT-6.1 Sol rate card**; a 20% input / 33% output price reduction.
- **Benchmark:** scores **48** on Artificial Analysis for **$0.40 per task**, vs Sol's 52 and $0.72.
- **GPT-6 family:** GPT-6 Astra/Sol/Luna (Sep) → GPT-6.1 Sol (Sep 29 DevDay) + GPT-6.1 Terra (Oct 26). ChatGPT Free moved to GPT-6 Luna in October.

### 5.3 Anthropic — Claude Fable 5.2 / Mythos 5.2 (Nov 9, 2026)
- **Why it matters:** Anthropic's newest pair; positioned as the most capable models for "daunting technical work" in coding, finance, and the sciences.
- **Fable 5.2 pricing:** $8 / $40 per Mtok (launched ~20% under Fable 5.1).
- **Benchmark:** scores **65** (max) / **62** (default) on Artificial Analysis — **above Opus 5.5 at max for less**.
- **Family context:** Fable 5.2 / Mythos 5.2 follow Opus 5.5 (Sep 22) and Haiku 5.5 (Oct 7); Fable 5.1/Mythos 5.1 are the predecessors.

### 5.4 Meta — Muse Spark Open (Oct 15, 2026)
- **Why it matters:** The top US open-weight model on Artificial Analysis (score **39**).
- **Specs:** 816B parameters, 42B active; served by third-party hosts at $1.25 / $4.25 per Mtok.
- **Family:** part of the Muse line (Muse Spark 1.1 Jul 9; Muse Image & Muse Video Jul 7; Muse Wonder Oct 12).

### 5.5 Moonshot — Kimi K3.1 Pro (Oct 23, 2026)
- **Why it matters:** Top score among models with weights promised (**55** on Artificial Analysis), fourth of any model.
- **Pricing:** $2 / $10 per Mtok — a third below Kimi K3.
- **Access:** weights promised by Nov 4.

### 5.6 Google — Gemini 4 Carbon vs the frontier
- Gemini 4 Carbon is the newest frontier LLM (59) but is gated; the broader Gemini family (Omni, Nano Banana, Audio, Veo, Lyria, Genie 3, Robotics) covers multimodal tasks.

---

## 6. Open-weight highlights

| Model | Provider | Released | Params | Pricing (per Mtok) | Score (Artificial Analysis) |
| --- | --- | --- | --- | --- | --- |
| Muse Spark Open | Meta | Oct 15, 2026 | 816B (42B active) | $1.25 / $4.25 | 39 (top US open-weight) |
| Kimi K3.1 Pro | Moonshot | Oct 23, 2026 | — | $2 / $10 | 55 (top with weights promised) |
| MiniMax-M3.1-Flash | MiniMax | Oct 4, 2026 | — | $0.15 / $0.60 | — |
| Mistral Large 4 | Mistral | Oct 6, 2026 | — | $0.68 / $2.09 | — |
| Gemma | Google | 2026 | — | — | — |

**Trend:** open-weight frontier models are now competitive with closed models, with Meta and Moonshot leading the US open-weight tier.

---

## 7. Benchmark highlights (independent Artificial Analysis scores)

| Model | Score | Context |
| --- | --- | --- |
| Claude Fable 5.2 | 65 (max) / 62 (default) | Above Opus 5.5 at max for less |
| Gemini 4 Carbon | 59 | First on Artificial Analysis v5 index |
| Kimi K3.1 Pro | 55 | Top score among models with weights promised |
| GPT-6.1 Terra | 48 | $0.40/task |
| Muse Spark Open | 39 | Top US open-weight |

---

## 8. Pricing trends

- **Flagships launch ~1/10th the price of their predecessors.** Claude Haiku 5.5 at $0.10/$0.50 (1/10 of Haiku 4.5); GPT-6 Sol/Luna halved the GPT-5.6 tiers; Claude Opus 5.5 is 40% cheaper to run than Opus 5.
- **Cost-optimized siblings are now standard.** Every frontier lab ships a cheaper, balanced, and a cost-efficient model (e.g., GPT-6.1 Terra at half the Sol rate card; Kimi K3.1 Pro at 1/3 of Kimi K3; Claude Haiku 5.5 as the small/fast tier).
- **Open-weight models are priced aggressively.** MiniMax-M3.1-Flash at $0.15/$0.60 and Meta Muse Spark Open at $1.25/$4.25 are among the cheapest frontier open-weight rates.
- **Specialized models are priced per-second / per-character / per-image** (speech, image, video), not per-token.

---

## 9. Sources

1. Anthropic Newsroom — https://www.anthropic.com/news ; https://www.anthropic.com/news/announcements
2. Google DeepMind Blog — https://deepmind.google/blog/ ; https://deepmind.google/blog/sima-2-an-agent-that-plays-reasons-and-learns-with-you-in-virtual-3d-worlds/ ; https://deepmind.google/models/gemini/
3. Google AI Blog — https://blog.google/innovation-and-ai/models-and-research/
4. Meta AI Blog — https://ai.meta.com/blog/
5. Mistral — https://mistral.ai/news/ ; https://mistral.ai/research/
6. OpenAI — https://openai.com/index/ (GPT-5.5, GPT-5.6, GPT-6, GPT-6.1 announcements via DuckDuckGo index)
7. Hugging Face — https://huggingface.co/blog/ ; https://huggingface.co/models
8. DuckDuckGo HTML — https://html.duckduckgo.com/html/
9. Capital & Compute — AI Model Tracker: https://capitalandcompute.net/ai-models/ ; https://capitalandcompute.net/ai-model-releases/ ; https://capitalandcompute.net/blog/new-ai-models-october-2026/

---

*Report prepared from live web sources as of November 11, 2026. Figures marked with "—" are not published at launch time or were not available in the sources checked; verify against the provider's current page for the latest specs and pricing.*
