# Spatial fingerprint / causal noise subtraction lab

**Isolation:** writes stay in this folder. Parent captures, labels, tools, trackers and firmware remain unchanged. No paid calls or added dependencies.

## Current direction: fixed pendant only

The user rejected collar relocation. Keep the existing hardware and microphone orientation. The physical-next-step proposal at the bottom is historical and superseded.

New pendant-only follow-up: [presence01/REPORT.md](presence01/REPORT.md). Nonlinear spatial likelihood templates with 500 ms causal context reach **89.1% recall / 3.9% false-owner**, versus **84.5% / 4.6%** for the temporally matched broad-ratio control. The recall gain is +4.57 pp, narrowly below the predeclared +5 pp screen. Neither is ready for deployment.

Source-disjoint synthetic mixtures show +14.0 / +13.5 pp recall gains at -5 / 0 dB, but only 33.7% / 53.7% absolute recall, and owner-absent acceptance increases from 0/652 to 6/652. Naive temporal pooling also increases false-owner errors near known label transitions. These residuals matter more than the pooled headline.

The next substantive software candidate is enrollment-conditioned frame-level target-speaker detection/extraction with separate overlap states, not another scalar-threshold tweak. Research implementations/checkpoints are linked in the new report; no neural model was installed or evaluated here.

Run the new experiments with the existing parent Python:

```powershell
..\..\.venv\Scripts\python.exe -m unittest test_probe test_presence -v
..\..\.venv\Scripts\python.exe presence.py presence03
..\..\.venv\Scripts\python.exe mixtures.py mixtures03
..\..\.venv\Scripts\python.exe presence_report.py presence03 mixtures03
```

Use new output names each time. Settings live in `presence_config.json` and `mixture_config.json`. No future frames are used by the causal models. The neural next step may investigate explicit buffered lookahead separately.

## Initial probe outcome (historical)

Seven learned feature arms tested on eight recording holdouts, 5,500 selected legacy-labelled frames. Neither compact complex spatial features nor causal background subtraction improved on broad ratios. No candidate met the predeclared improvement/safety screen. These negative results do not rule out full RTF estimation or temporal source models.

Full measured results and limitations: [run03/REPORT.md](run03/REPORT.md).

| Method | Owner recall | Negative-frame false-owner rate |
|---|---:|---:|
| Existing frozen slice replay | 88.6% | 3.3% |
| Learned broad ratios | 75.2% | 5.0% |
| Compact complex spatial features | 70.9% | 4.3% |
| Causal noise-subtracted ratios | 72.5% | 5.1% |

The incumbent's historical tuning used this campaign; it is not an untouched held-out baseline. Legacy truth is partly reconstructed from its earlier predictions and manual error flags. Negative frames include ambient noise, not exclusively other speech. No music/overlap performance is established.

**Useful finding:** broad ratios' pooled 5.0% false-owner rate hides 15.8% on held-out REC_0013. Also distinguish false-owner rate from contamination of accepted owner evidence: the incumbent accepted 1,434 true-owner and 130 negative frames, so 8.3% of its accepted-owner frames are negative on this selected corpus. Neither number estimates whole-day memory corruption.

## Reproduce

From this folder, using the parent's existing read-only environment:

```powershell
..\..\.venv\Scripts\python.exe -m unittest test_probe -v
..\..\.venv\Scripts\python.exe probe.py run05
..\..\.venv\Scripts\python.exe summarize.py run05
```

`run05` must not exist; use a different new name for each run. Outputs outside this experiment folder are refused. All model/feature settings live in `config.json`; CLI takes output paths only.

- `run01/`: empty failed attempt, stopped on REC_0007's unmatched trailing telemetry frame. Kept for the log; no results claimed.
- `run02/`: initial five-arm screen.
- `run03/`: seven-arm follow-up, source snapshot, predictions, metrics and incumbent comparison.
- `run04/`: independently repeated seven-arm run; `results.json` and all 38,500 prediction rows byte-identical to run03. Original five arms also exactly match run02.
- `TRACKER.md`: predeclared screens, progress, decisions and negative-results ledger.

No production files or manual commands changed. Next evidence needed: new independently labelled, multi-session matched capture tests. A temporary collar-height mic versus the original pendant and a separate removable-baffle condition would test physical alternatives rather than another threshold sweep. New recordings/mount changes require the user; no hardware action was taken.
