# Brain2 ShipV2 — Unified Production Pipeline

`ShipV2/` is the production milestone achieved after the 25-participant / 34-recording / 656-line campus field evaluation (`research_eval/FINAL_RESEARCH_CONCLUSION.md`).

## Key Upgrades in `ShipV2` Over `ShipV1`

1. **Single Blended Spatial Detector (`brain2_v2_blended`) — 50% Lower LLM Signal Credit Burn & 50% Smaller DB:**
   - `ShipV1` ran two separate candidate arms (`argon_t8_edge_bilateral_0ms` and `argon_anchored_lookahead150ms`), storing duplicate A/B segment rows and invoking two separate Gemini signal-extraction calls per session.
   - `ShipV2` blends the 0 ms bilateral edge margin and 150 ms anchored lookahead margin at the frame level (`0.5 * m0 + 0.5 * m1`, threshold `0.0`) inside `brain2/detectors.py` under a single canonical candidate (`brain2_v2_blended`).

2. **Joint Session-Cluster Biometric + Spatial Resolution (`SingleWearer_Cluster` + Split-Merge in `brain2/ecapa_resolution.py`):**
   - Evaluates **all** diarized speaker clusters in each session against the wearer's single enrollment vector (`0.70 * ECAPA_top_sim + 0.30 * cluster_spatial_share`).
   - Enforces the physical constraint that one person wears the pendant per session (`v2_primary_wearer_cluster`), while automatically merging diarization splits of the wearer (`v2_split_wearer_cluster_merged` when `top_sim >= 0.55`, within `0.05` of `max_top_sim`, and `cluster_spatial_share >= 0.45`).
   - Falls back cleanly to line-level blended spatial physics (`spatial_line_fallback`) for short turns (`< 2.5 s`) or unenrolled users.
   - **Proven Performance (573 human-verified campus lines across 23 wearers):**
     - **90.0% Decided Accuracy** (`90.5%` on Batch 2, within `~1%` of Gemini's `91.4%` diarization ceiling)
     - **96.3%–98.6% Coverage** (`100%` primary-wearer identification across all 34 recordings)
     - **+18.6% to +27.5% higher overall accuracy** than 1-mic voiceprint-only baselines.

## Usage

Run from `D:\projects\brain2v2\ShipV2`:

```powershell
# Start the ShipV2 HTTP API server
..\.venv\Scripts\python.exe -B main.py serve --host 127.0.0.1 --port 8765

# Run the full V2 pipeline on a recording
..\.venv\Scripts\python.exe -B main.py run <path-to-wav>

# Start the read-only MCP stdio server
..\.venv\Scripts\python.exe -B main.py mcp
```
