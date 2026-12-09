# Spark-X 4B & 1.7B Local SLM Systems Evaluation

Empirical evaluation, prototype artifacts, session forensics, and upstream `XHToken/Spark-X2.6` verification (`#33`, `#19`, `#20`) testing local small language models (**Spark-X 2.6-4B** and **Spark-X2.6-1.7B**) across `llama.cpp`, `DSpark` speculative decoding, and an iterative tool-calling harness (`DeepSeek Harness`) on consumer hardware (**Intel Core i7-4930K, 32GB DDR3, 1× NVIDIA RTX 3060 12GB, Windows 11 x64 + WSL2**).

Rather than synthetic single-turn benchmarks, this repository collects real multi-step prototype tasks—in C11, Rust, and Python—alongside **honest forensic audits of where the 4B/1.7B models failed, skewed benchmarks, left subtle systems bugs, or required human/frontier intervention**.

> **Note on Holdout Set:** Roughly ~25% of the hardest multi-step agentic tasks (autonomous binary reverse engineering and adversarial SAST/SARIF suites) are kept private locally to avoid training-data contamination for future model releases.

---

## Repository Structure

```text
├── 00_Master_Reports_and_Documentation/
│   ├── BENCHMARK_CHRONICLES_AND_METHODOLOGY.md   # Full methodology, runtime flags & harness setup
│   ├── spark-x-final-evaluation-v6.1-EN.md       # English evaluation report (internal rubric)
│   └── spark_x_definitive_frontier_synthesis.md  # 4B vs 1.7B failure/success analysis
│
├── 01_Foundation_L1_16/
│   └── system_health_audit.py                    # System telemetry script (CPU/RAM/Disk/GPU)
│
├── 02_Architecture_and_Web_L17_20/
│   ├── telemetry_microservice.py                 # Background sampler thread + sequential HTTPServer + SQLite
│   ├── telemetry_dashboard.py                    # HTML/CSS dashboard prototype
│   ├── telemetry_websocket_server.py             # Pure-stdlib RFC 6455 WebSocket prototype
│   ├── test_*.py                                 # Unit & integration tests
│   └── Launch_WebSocket_Dashboard.bat
│
├── 03_RealTime_Gaming_DualSnake/
│   └── dual_snake_cyberpunk.py                   # Multi-threaded Tkinter game + A* bot (post-audit fixed)
│
├── 04_Systems_L25_30/
│   ├── spark_lang.py / test_spark_lang.py        # Tree-walking interpreter prototype & REPL (33/33)
│   ├── spark_fuzz.py / test_spark_fuzz.py        # Educational PE/ELF parser & Python-target fuzzing harness (5/5)
│   ├── spark_raft.py / test_spark_raft.py        # Simplified 3-node Raft prototype over TCP JSON (8/8)
│   └── spark_dock.py / test_spark_dock.py        # Educational 3D quaternion Metropolis-Hastings simulation (9/9)
│
├── 05_HFT_C11_Matching_Engine/
│   ├── hft_matching_engine.c                     # Original 4B C11 LOB (had benchmark skew)
│   ├── hft_matching_engine_fixed.c               # Post-audit C11 LOB prototype (167–704 ns/op)
│   ├── _clock_probe*.c / probe_qpc.c             # Win32 QPC hypervisor timer probes
│   └── session_41e8ced0_digest.txt               # 418-step session trace
│
├── 06_PhotoCraft_Rust_Engine/
│   ├── noise.rs                                  # Pure-Rust fBm value noise + separable box blur
│   ├── render_noise_demo.rs / render_composite_demo.rs
│   └── Cargo.toml                                # Extracted snapshot (requires parent photocraft workspace to build)
│
├── 07_Forensics_and_Session_Logs/
│   ├── session_cdf40103_dump.txt                 # 4B Dual-Snake trace (99.31% KV cache hit)
│   ├── session_552a23da_dump.txt                 # 1.7B Dual-Snake trace (37-step loop trap)
│   ├── turn5_detailed_story.txt                  # PhotoCraft WSL2 9P trace (305 turns)
│   ├── forensics_metrics_full.json               # Token & KV-cache telemetry
│   ├── controlled_ab_per_step_traces.json        # Discussion #33: 1.7B A/B compaction replay (Runs A-D)
│   ├── dual_snake_cyberpunk_prefix.py            # Standalone 764-line pre-fix script for Runs C/D
│   ├── issue19_traces/                           # Issue #19: 15 request/response JSONs (seeds 42, 43, 44)
│   └── issue20_dspark/                           # Issue #20: DSpark n-max=7 benchmarks & b12839 repro log
│
└── 10_Model_Research_Deliverable/
    ├── AI-Models-Research-2026.md                # Output of Nov 11 web-research & synthesis benchmark task
    └── AI-Models-Research-2026-Full-Spectrum.md  # Full-spectrum model catalog task output
```

---

## Known Prototype Limitations (Audited)

To keep this evaluation strictly honest, these artifacts are **model-generated prototypes** rather than production software. Code review identified the following concrete limitations:

1. **Sequential HTTP in `telemetry_microservice.py`**: Uses `http.server.HTTPServer` (sequential request handling) rather than `ThreadingHTTPServer`; only the background metric sampler runs on a separate thread.
2. **HFT Hash Deletion & `active_ids` in `hft_matching_engine_fixed.c`**:
   - Open-addressing `hash_remove` clears slots directly without tombstones or backward-shift repair, which can break linear-probing lookup chains for colliding keys after cancellations.
   - `active_ids` is not pruned when a resting order is fully filled during `match_levels`, so later cancel attempts can target already-filled IDs.
   - Initial `107 ns/op` headline telemetry from the 4B model was skewed by premature order release and 92% empty-book cancels.
3. **Simplified Raft Prototype (`spark_raft.py`)**: Uses unframed JSON over TCP (vulnerable to stream coalescence under load) and simplified log/safety checks validated on a 3-node local test rather than full Raft protocol invariants.
4. **Educational Fuzzer & Docking (`spark_fuzz.py`, `spark_dock.py`)**: `spark_fuzz.py` exercises synthetic Python targets via hex CLI arguments rather than general-purpose native binary fuzzing; `spark_dock.py` uses synthetic data and simplified scoring rather than a scientifically validated docking engine.
5. **Workspace-Dependent Rust Snapshot (`06_PhotoCraft_Rust_Engine`)**: `Cargo.toml` inherits workspace dependencies from `storytold/photocraft` and does not build standalone outside that parent workspace.
6. **Internal Rubric Scoring**: Numeric scores (e.g., `237.5/250`) reflect an internal project rubric for comparing local SLM runs, not an independent standardized benchmark.

---

## Key Behavioral & Harness Findings (4B vs 1.7B)

* **4B Sustained Context & Self-Correction**: Maintained **99.31% KV cache hit rate** at 32.3 TPS (964 ms TTFT) up to 112K+ tokens, diagnosed a WSL2 9P shadow-write path mismatch via `stat`/`mtime`, and wrote Win32 QPC timer probes when sandbox clocks returned `0 ms`.
* **1.7B Compaction Thrashing & Descriptor Trap**: Dropped to **48.84% KV cache hit rate** (3.34s–7.9s TTFT spikes) when harness auto-compaction triggered at ~31.5K tokens, and entered a **37-step autoregressive loop** over Python's descriptor protocol (`TypeError` on monkey-patched `self`).

### Follow-up: Controlled Auto-Compaction A/B Replay (Dec 1, 2026)

Following maintainer feedback on [XHToken/Spark-X2.6#33](https://github.com/XHToken/Spark-X2.6/discussions/33), we replayed the exact pre-fix `dual_snake_cyberpunk.py` (764 lines) and `Spark-X2.6-1.7B.Q8_0` blob (`131,072` context, `maxTokens=32,768`, `--temp 0.6`) on `llama.cpp b12839` + `DSH 0.2.3-alpha.3` to isolate harness compaction from model looping:

| Run | Auto-Compaction | Prompt Variant | Compactions | Peak Context & Cache-Read Share | First Repeated Error | Stop Reason |
|---|---|---|---|---|---|---|
| **A** (`ebf3121a`) | **ON** (`auto: true`) | Exact Step-1 prompt | `prune` + 5× `start/end` (Steps 10–14) | `98.5%` (Step 6) → **`29.7%–36.0%`** (Steps 11–14) | None (3 one-off script errors resolved) | `completed` (15 steps) |
| **B** (`58282ae4`) | **OFF** (`auto: false`) | Exact Step-1 prompt | **0** | `29,216` tok (`84.4%` at Step 3; `96.5%` Step 1) | None (static read/grep only) | `completed` (3 steps) |
| **C** (`681a554a`) | **OFF** (`auto: false`) | Forced runtime `pwsh` verification | **0** | **`99.4%–99.8%`** up to **`131,072`** tok | `RecursionError` at `dual_snake_cyberpunk.py:663` (Steps 18, 20, 22) | `max-tokens` (29 steps) |
| **D** (`f51034d7`) | **ON** (`auto: true`) | Forced runtime `pwsh` verification | **82** (`prune` + `start/end` thrashing) | `99.4%` (Step 13) → **`28.7%–37.6%`** (Steps 14–48) | Repeated `test_snapshot_render_loop.py` `GameSnapshot` error (Steps 33, 35, 41, 44, 47) | `aborted` by user at Step 50 (infinite loop) |

Full per-step token, cache-read, compaction, and error traces for all four runs are published in [`07_Forensics_and_Session_Logs/controlled_ab_per_step_traces.json`](07_Forensics_and_Session_Logs/controlled_ab_per_step_traces.json).

**Result:** Comparing **Run C vs Run D** on the exact same forced-runtime task isolates the root causes cleanly: the KV-cache collapse (`99.4% → 28.7%`) and compaction-amnesia loop are **100% caused by DSH auto-compaction thrashing** around `32,768` tokens (`131,072 − 32,768 − 65,536` default headroom), whereas `1.7B`'s Python monkey-patching failure mode persists even with compaction OFF and `99.8%` cache hit.

### Follow-up: Upstream Verification for `Spark-X2.6` Issues `#19` & `#20` (Dec 8–9, 2026)

Hardware-verified on Windows 11 Pro x64 (`i7-4930K`, `NVIDIA RTX 3060 12GB`, `CUDA 12.8`) with `Spark-X2.6-4B.Q8_0` (`sha256-145c2aa606820663f26ad530b8fc141ed885e2e9ca29f9be7c3bfe8931d58b81`) at `32,768` context (`-fa on -ctk f16 -ctv f16 --reasoning-format deepseek-legacy --jinja`):

1. **Issue [#19](https://github.com/XHToken/Spark-X2.6/issues/19) — `none` / `low` / `high` Thinking Routing & 3-Seed Convergence (`llama.cpp b12839`):**
   - Verified `chat_template_kwargs` routing for the model's supported modes (`none` = 0 reasoning chars; `low` & `high` produce distinct trajectories).
   - Tested Tarjan articulation-points coding at `max_tokens=8192` across 3 seeds (`42`, `43`, `44`): **`high` exhausted all `8,192` tokens inside `<think>` with `0` answer chars in 3/3 seeds**, while **`low` converged with full code in 2/3 seeds** (`4,257` and `6,042` tokens `stop`) and hit the `8,192` cap in `1/3` seeds (`44`).
   - Full per-run `request` and `response` JSON traces (15 runs + `summary.json`) are archived in [`07_Forensics_and_Session_Logs/issue19_traces/`](07_Forensics_and_Session_Logs/issue19_traces/).

2. **Issue [#20](https://github.com/XHToken/Spark-X2.6/issues/20) — `DSpark` Speculative Decoding & Compatibility (`XHToken/llama.cpp` `22c0ae1` vs. `b12839`):**
   - **Compatibility:** Upstream `llama.cpp b12839` exits on draft load (`EXIT_CODE=1`, missing `blk.0.attn_q_norm.weight`) with `Spark-X2.6-4B-DSpark.gguf` (`sha256: 5f460ae36413609e3d1dd02ab6b5ac73ce0b7401569d934dce6e01116084f4b7`, `1,254,293,728` bytes / `1.168 GiB`); `XHToken/llama.cpp` (`22c0ae1871b60123c5afc008a78fe9c6fffa2858`) builds cleanly on Windows MSVC `19.44` after adding `#include <algorithm>` in `src/llama-context.cpp` and `-DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF`.
   - **Throughput & No-Gain Boundary (`n-max=7`, `+1,703 MiB` VRAM):** Delivers **`1.99×–2.46×` decode speedup (`102–146 tok/s`)** on coding/reasoning (`145.95 tok/s` / `3.134s` vs `59.31 tok/s` / `8.208s` on Tarjan), while very short `23`-token JSON outputs see slower end-to-end wall time (`0.831s` vs `0.507s`). Benchmark JSONs & `b12839` repro log are archived in [`07_Forensics_and_Session_Logs/issue20_dspark/`](07_Forensics_and_Session_Logs/issue20_dspark/).

---

## Quick Verification

All public Python modules use the **Python standard library only** (zero `pip` dependencies).

```powershell
# 1. Core Python suites (01, 02, 04)
python 01_Foundation_L1_16/system_health_audit.py
python -m unittest discover -s 02_Architecture_and_Web_L17_20 -p "test_*.py"
python 04_Systems_L25_30/test_spark_lang.py
python 04_Systems_L25_30/test_spark_fuzz.py
python 04_Systems_L25_30/test_spark_raft.py
python 04_Systems_L25_30/test_spark_dock.py

# 2. C11 HFT Matching Engine Prototype (MinGW / GCC)
gcc -Wall -Wextra -O3 -std=c11 05_HFT_C11_Matching_Engine/hft_matching_engine_fixed.c -o hft_engine.exe
.\hft_engine.exe
```

## License

[MIT](./LICENSE)
