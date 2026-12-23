# SOL_AREA — fixed-pendant enrollment experiment desk

All experiment code, copied data, dependencies, models, caches and outputs stay here. The rest of Brain2 is read-only except [SOL]-tagged append-only research findings in root TRACKER.md, per the user's request.

Current experiment: a frozen shared pretrained target-speaker extractor plus existing owner reference recordings. No training per user, no hardware changes, no audio uploads, no paid APIs.

## Result

**Shared frozen-model conditioning worked on one controlled mixture; reliable owner tagging did not.**

- Same 1,881,017 model weights, no retraining: changing references switched the extracted speaker. Synthetic extraction improvement: owner **+3.59 dB**, friend **+7.32 dB**.
- A dev-frozen extracted-energy threshold still failed: **45.65% test owner recall (21/46 frames), 0/68 observed friend false owners**, and 0/104 dev owner recall. Tiny, correlated, telemetry-selected samples; no product accuracy claim.
- This candidate needs **positive AND negative speech references**. The friend reference came from a different span of the same friend recording. It does NOT establish single-reference setup or unseen-person rejection.
- First failed attempt is preserved in run01; run02/run03 repeat the declared speech-reference follow-up.

Full report: [run02/REPORT.md](run02/REPORT.md). Live output shows model weights/buffers identical before/after. See TRACKER.md for predeclared screens and decisions.

## Listen locally

Open these in an audio player; all are derived copies, not modified originals:

- `run02/overlap.input.wav`
- `run02/overlap__reference_owner.extracted.wav`
- `run02/overlap__reference_friend.extracted.wav`

SI-SDR comparisons are measured; SOL has not claimed a listening judgment.

## Commands (from SOL_AREA)

```powershell
..\.venv\Scripts\python.exe -B -m unittest test_experiment -v
..\.venv\Scripts\python.exe -B experiment.py check
..\.venv\Scripts\python.exe -B experiment.py run run04
..\.venv\Scripts\python.exe -B report.py run04
..\.venv\Scripts\python.exe -B verify.py
```

Output directories must be new. All tuning is in `config.json`; every results.json saves the executed configuration and source provenance. `setup_lab.py` prepared copied assets, pinned code/model and minimal dependencies in this folder only. Parent torch is reused read-only. Do not install into the parent .venv.

Original private audio, derived audio, model binaries, vendor code, dependencies and caches are excluded by this folder's `.gitignore`. No files were staged or committed.

**License warning:** the initial small pretrained candidate has non-commercial/restrictive terms. It is an evaluation lead, not a commercially cleared deployment model.
