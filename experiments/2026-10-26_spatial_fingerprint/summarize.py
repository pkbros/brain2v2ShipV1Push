"""Create an additive report with the exact incumbent replay, no cloud calls."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

from probe import HERE, digest, metrics


def pct(value):
    return '-' if value is None else f'{100 * value:.1f}%'


def main():
    run = (HERE / sys.argv[1]).resolve()
    assert run.is_relative_to(HERE)
    report_path = run / 'REPORT.md'
    assert not report_path.exists(), 'Reports are immutable; choose a new run'
    doc = json.loads((run / 'results.json').read_text(encoding='utf-8'))
    rows = list(csv.DictReader((run / 'predictions.csv').open(encoding='utf-8')))
    # Import only the existing telemetry reader/slice implementation, no caches
    # written into the parent experiment, and no heavy/model functions called.
    sys.dont_write_bytecode = True
    reference = HERE.parent / '2026-10-22_dual_mic_diarization' / 'witnesses.py'
    spec = importlib.util.spec_from_file_location('incumbent_readonly', reference)
    witness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(witness)
    base = (HERE / doc['config']['captures']).resolve()
    incumbent, all_y, all_flag = {}, [], []
    for cap in doc['config']['cases']:
        _, flags = witness.tdoa_slices(witness.read_telemetry(base / f'{cap}.csv'))
        selected = [r for r in rows if r['arm'] == 'broad_ratios' and r['capture'] == cap]
        y = np.array([int(r['truth']) for r in selected])
        scores = np.array([int(flags[int(r['frame'])]) for r in selected])
        incumbent[cap] = metrics(y, scores, 0.5)
        all_y.extend(y)
        all_flag.extend(scores)
    pooled = metrics(np.array(all_y), np.array(all_flag), 0.5)
    baseline = {'source': str(reference), 'sha256': digest(reference),
                'folds': incumbent, 'pooled': pooled}
    (run / 'incumbent.json').write_text(json.dumps(baseline, indent=2) + '\n', encoding='utf-8')
    unchanged = all(digest(Path(p)) == h for files in doc['sources_sha256'].values() for p, h in files.items())
    assert unchanged, 'Source evidence changed since the run'
    text = [
        '# Spatial acoustic fingerprint: exploratory results', '',
        'Date: 2026-10-26. **Neither candidate cleared the predeclared screen. Nothing is promoted.**', '',
        '## What was tested', '',
        'Eight whole-recording holdouts, 5,500 selected 50 ms frames: 1,619 owner and 3,881 negative. '
        'For each outer test recording, fit a fixed regularized logistic model on the other seven. '
        'Choose its acceptance threshold from inner whole-recording-held-out scores on those seven '
        'at empirical <=5% negative acceptance. No test labels enter fitting or threshold selection. '
        'Standardization is fitted on training frames only, never on a test session. '
        'Recordings have equal total fitting weight before class weighting. '
        'No temporal smoothing, NN, cloud API, firmware change, or audio filtering.', '',
        'All models output owner acceptance versus abstention. Recall loss is withheld owner evidence, '
        'not proof of an other speaker. Accepted fraction below is selected-frame coverage, not whole-day coverage.', '',
        'Broad ratios: 100-6000 / 100-300 / 300-2000 / 2000-6000 Hz top/front energy ratios. '
        'Fine ratios: eight bands between 100 and 6000 Hz. Complex spatial: fine ratios plus '
        'real/imaginary normalized cross-spectrum per band. Shape/phase removes each frame\'s '
        'mean band ratio. This is a compact RTF-related proxy, not a full source-separated RTF estimator.', '',
        'Causal noise subtraction: per-channel, per-band 20th percentile over the latest 200 PRIOR '
        'telemetry-inactive frames. Subtract from current energy with a 5% relative energy floor. '
        'No owner labels, no future frames. Its success depends on inactive frames actually representing '
        'background; continuous music can leave that estimate stale. This follow-up was declared after '
        'seeing the first five arms, so the overall study is exploratory.', '',
        '## Pooled results', '',
        '| Arm | Owner recall | False-owner rate | Owner precision | Accepted fraction | TP / FP |',
        '|---|---:|---:|---:|---:|---:|']
    arms = {'incumbent_slice_rule': {'pooled': pooled, 'folds': incumbent}, **doc['results']}
    for arm, r in arms.items():
        m = r['pooled']
        text.append(f"| {arm} | {pct(m['recall'])} | {pct(m['false_owner'])} | {pct(m['owner_precision'])} | {pct(m['accepted_fraction'])} | {m['tp']} / {m['fp']} |")
    text += ['', 'Incumbent is the existing frozen 2 s slice replay, evaluated on exactly the same selected '
             'frames. It is NOT the learned telemetry_model arm. Its historical thresholds were developed '
             'using this campaign, so it is a reference, not an untouched out-of-campaign test.', '',
             '## Every recording', '']
    for arm, r in arms.items():
        text += [f'### {arm}', '', '| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |',
                 '|---|---:|---:|---:|---:|---:|']
        for cap, f in r['folds'].items():
            auc = '-' if f['auc'] is None else f"{f['auc']:.3f}"
            text.append(f"| {cap} | {f['owner_n']} / {f['other_n']} | {auc} | {pct(f['recall'])} | {pct(f['false_owner'])} | {f['fp']} |")
        text.append('')
    broad = doc['results']['broad_ratios']['pooled']
    text += ['## Predeclared screen', '',
             'Pass requires >=5 percentage points more pooled owner recall than broad ratios, '
             '<=5% pooled false-owner, and <=10% false-owner on every negative-containing recording.', '',
             '| Candidate | Recall gain | Worst recording false-owner | Screen |',
             '|---|---:|---:|---|']
    for arm, r in doc['results'].items():
        p = r['pooled']
        worst = max(f['false_owner'] for f in r['folds'].values() if f['false_owner'] is not None)
        gain = p['recall'] - broad['recall']
        passed = gain >= 0.05 and p['false_owner'] <= 0.05 and worst <= 0.10
        text.append(f'| {arm} | {100 * gain:+.1f} pp | {pct(worst)} | {"PASS" if passed else "FAIL"} |')
    text += ['', '## What these results do and do not establish', '',
             '- More spectral detail and compact phase/coherence features did not improve the tested '
             'linear detector. This does not prove all RTF estimators, temporal models, or arrays cannot work.',
             '- Simple causal inactive-frame noise subtraction did not improve pooled recall. '
             'It is not a validated fix for road noise or music.',
             '- The broad-ratio pooled 5.0% false-owner rate hides 15.8% on REC_0013. '
             'Calibration on other recordings did not enforce the test-recording safety budget.',
             '- Removing overall level-ratio information (shape_phase) did not uncover a stronger '
             'gain-independent identity cue in this representation.',
             '- Hand truth is reconstructed from the incumbent pred plus wrong flags, with unmarked '
             'decisions assumed correct. It excludes pred=none, marked overlap and missing audio. '
             'This is selected legacy truth, not a fresh independent annotation of all speech.',
             '- REC_0013 protocol negatives include silence/noise, not exclusively other speech. '
             'Other-only session labels also cover noise within active frames. Reported false-owner '
             'rates are therefore negative-frame acceptance, not pure non-owner-speech error.',
             '- All files share one recording campaign. A recording holdout is weaker than a held-out '
             'day, wearer, enclosure, or guaranteed different speaker/environment. Only two captures '
             'contain both classes. Single-class AUC is undefined. Adjacent frames are correlated; '
             '5,500 frames are not 5,500 independent trials. No zero-error or confidence-bound claim.',
             '- Street REC_0008, music REC_0015-17, real overlap, motion, and new placements are not '
             'scored here. No generalization claim for those cases. One unmatched trailing telemetry '
             'frame in REC_0007 is excluded; exact audio-time and zero-drop checks pass on the remainder.',
             '- Same filtering on both microphones does not itself create differential group delay. '
             'A bad naive-mix transcription result does not establish that aligned beamforming is '
             'impossible, and equal port recess depth alone does not prove identical acoustic transfer functions.', '',
             '## Decision and next discriminating test', '',
             'Keep firmware and shipping pipeline unchanged. Do not train a bigger network on these '
             'same labels or promote a pooled result. The next useful experiment changes the evidence: '
             'a temporary collar-height owner mic plus the existing outward reference, compared with '
             'the original pendant in matched close-left/right, head-turn, walking and overlap takes. '
             'A removable baffle can be a separate third condition, not combined with relocation. '
             'Use independent owner/other/overlap annotations, >=3 new sessions, a frozen dev threshold, '
             'and report per-condition recall, negative acceptance and abstention. '
             'Suggested predeclared target: >=85% clean-owner recall at <=1% other-speech false-owner '
             'on each test condition; overlap remains a separate safety test, not automatic owner verification. '
             'These are proposed targets, not measured achievements.', '',
             '## Reproduction / provenance', '',
             '- `probe.py run04` reproduces the feature/model experiment; output directory must be new.',
             '- `summarize.py run04` adds this report and exact incumbent metrics.',
             '- `python -m unittest test_probe -v`: 11 checks cover gain invariance, channel swapping, '
             'known gain, zero input, threshold ties/budget, protocol boundaries, and causal subtraction.',
             '- `results.json` records source SHA-256, code SHA-256, package versions, parent commit, '
             'config, every fold and its frozen threshold. `predictions.csv` retains per-frame evidence. '
             '`probe_snapshot.py` preserves the executed implementation.',
             f'- Parent reference: `{doc["parent_commit"]}` (working tree already modified at session start).',
             f'- Incumbent implementation SHA-256: `{baseline["sha256"]}`.',
             '- Every WAV, telemetry and hand-key source SHA-256 rechecked unchanged after execution.', '']
    report_path.write_text('\n'.join(text), encoding='utf-8')
    print('Incumbent:', json.dumps(pooled))
    print('Source evidence unchanged:', unchanged)
    print(report_path)


if __name__ == '__main__':
    main()
