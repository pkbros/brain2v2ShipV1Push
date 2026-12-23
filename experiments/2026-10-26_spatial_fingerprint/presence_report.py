"""Summarize immutable pendant-only runs and their residual failures."""
import argparse
import csv
import json
import wave
from pathlib import Path

import numpy as np

from probe import HERE, digest, truth


def pct(x):
    return '-' if x is None else f'{100 * x:.1f}%'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('presence_run', type=Path)
    parser.add_argument('mixture_run', type=Path)
    args = parser.parse_args()
    pdir, mdir = args.presence_run.resolve(), args.mixture_run.resolve()
    assert pdir.is_relative_to(HERE) and mdir.is_relative_to(HERE)
    out = pdir / 'REPORT.md'
    assert not out.exists()
    p = json.loads((pdir / 'results.json').read_text(encoding='utf-8'))
    m = json.loads((mdir / 'results.json').read_text(encoding='utf-8'))
    assert p['sources_sha256'] == m['sources_sha256']
    assert all(digest(Path(path)) == h for files in p['sources_sha256'].values() for path, h in files.items())
    lines = ['# Pendant-only: nonlinear spatial likelihoods and temporal context', '',
             '**Constraint:** existing pendant, microphone positions and orientation unchanged. '
             'Collar relocation is rejected. All prior physical-next-step proposals are superseded.', '',
             '## Findings', '',
             '- Causal 500 ms context improves broad-ratio owner recall from 75.2% to 84.5%. '
             'The earlier frame-only versus 2 s incumbent comparison did not isolate this temporal advantage.',
             '- Nonlinear per-band spatial likelihoods plus causal context reach 89.1% recall / 3.9% '
             'negative-frame false-owner, versus 84.5% / 4.6% for temporal broad ratios. '
             'This is a lead, not a passed acceptance screen or new field validation.',
             '- The template model reduces REC_0013 held-out false-owner from 18.7% to 7.7%, '
             'but quiet-owner REC_0002 recall drops from 83.4% to 70.7%. Report both.',
             '- Source-disjoint synthetic mixtures show a real recall gain, but absolute recall remains '
             'poor and absent-owner acceptance rises relative to the broad-ratio control. No screen passes.',
             '- Naive smoothing smears boundaries: the template false-owner rate near known label '
             'transitions increases from 24.1% to 43.1% (58 selected negative frames). '
             'Higher pooled recall must not be treated as safer word attribution.', '',
             '## Methods', '',
             'Same eight captures and 5,500 selected legacy-labelled frames as the initial probe. '
             'Whole-recording outer holdouts; thresholds come only from inner recording-held-out '
             'predictions on remaining recordings at empirical <=5% negative acceptance. '
             'No threshold tuning on outer test labels. Hyperparameters are fixed in presence_config.json.', '',
             'The template model fits owner and negative class-conditional Gaussian spatial distributions '
             'for each of eight bands, with 20% covariance shrinkage. Each band uses top/front level ratio '
             'and real/imag normalized cross-spectrum. The bounded log-likelihood ratio is combined '
             'across all bands (template_mean) or the strongest three (template_glimpses). '
             'It is a nonlinear spatial pattern matcher, NOT an enrolled neural speaker-identity model. '
             'The pattern is not guaranteed to be owner-unique.', '',
             'Every causal variant averages the current and nine preceding frame scores. Scores are '
             'computed on the full chronological stream, including inactive and unlabelled frames, '
             'BEFORE evaluation selects labelled active frames. This avoids accidentally smoothing '
             'across removed time gaps. It uses no future samples and does not filter audio.', '',
             '## Real-capture pooled results', '',
             '| Arm | Recall | False-owner | Precision | TP / FP |',
             '|---|---:|---:|---:|---:|']
    for arm, r in p['results'].items():
        v = r['pooled']
        lines.append(f"| {arm} | {pct(v['recall'])} | {pct(v['false_owner'])} | {pct(v['owner_precision'])} | {v['tp']} / {v['fp']} |")
    lines += ['', 'The earlier frozen firmware replay was 88.6% recall / 3.3% false-owner on this '
              'selection. Its thresholds were historically tuned on this campaign; it is not '
              'independent validation and the new template is not a demonstrated overall replacement.', '',
              '### Predeclared real-capture screen', '',
              '>=5 pp recall gain over causal broad ratios, pooled false-owner <=5%, and every '
              'negative-containing capture false-owner <=10%.', '',
              '| Arm | Recall gain vs causal broad | Worst capture false-owner | Screen |',
              '|---|---:|---:|---|']
    control = p['results']['broad_causal']['pooled']
    pcfg = p['presence_config']
    for arm, r in p['results'].items():
        v = r['pooled']
        gain = v['recall'] - control['recall']
        worst = max(f['false_owner'] for f in r['folds'].values() if f['false_owner'] is not None)
        ok = gain >= pcfg['minimum_recall_gain'] and v['false_owner'] <= 0.05 and worst <= pcfg['maximum_per_recording_false_owner']
        lines.append(f'| {arm} | {100 * gain:+.2f} pp | {pct(worst)} | {"PASS" if ok else "FAIL"} |')
    for arm, r in p['results'].items():
        lines += ['', f'### {arm}: every holdout', '',
                  '| Capture | Owner / negative frames | Recall | False-owner | AUC |',
                  '|---|---:|---:|---:|---:|']
        for cap, f in r['folds'].items():
            auc = '-' if f['auc'] is None else f"{f['auc']:.3f}"
            lines.append(f"| {cap} | {f['owner_n']} / {f['other_n']} | {pct(f['recall'])} | {pct(f['false_owner'])} | {auc} |")
    lines += ['', '## Transition residual (post-hoc diagnostic, not a tuned criterion)', '',
              'Selected scored frames within +/-500 ms of an adjacent pair of known, different '
              'legacy frame labels. Unknown labels are not invented. Only 60 owner and 58 negative '
              'frames qualify; these are correlated and do not cover every real speaker change.', '',
              '| Arm | Boundary owner recall | Boundary false-owner | TP / FP |',
              '|---|---:|---:|---:|']
    base = (HERE / p['config']['captures']).resolve()
    boundaries = {}
    for cap, mode in p['config']['cases'].items():
        with wave.open(str(base / f'{cap}.wav'), 'rb') as wav:
            n = wav.getnframes() // p['config']['frame_samples']
        y = truth(base / f'{cap}.frames.marked.csv', mode, n)
        changes = np.flatnonzero((y[1:] >= 0) & (y[:-1] >= 0) & (y[1:] != y[:-1])) + 1
        boundaries[cap] = {i for t in changes for i in range(max(0, t - 10), min(n, t + 11))}
    with (pdir / 'predictions.csv').open(encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for arm in ('broad', 'broad_causal', 'template_mean', 'template_mean_causal'):
        subset = [r for r in rows if r['arm'] == arm and int(r['frame']) in boundaries[r['capture']]]
        pos = [r for r in subset if r['truth'] == '1']
        neg = [r for r in subset if r['truth'] == '0']
        tp = sum(int(r['accepted_owner']) for r in pos)
        fp = sum(int(r['accepted_owner']) for r in neg)
        lines.append(f'| {arm} | {pct(tp / len(pos))} | {pct(fp / len(neg))} | {tp} / {fp} |')
    lines += ['', '## Source-disjoint synthetic mixtures', '',
              'Cross owner REC_0002/0007 with laptop REC_0003 or close-friend REC_0006 at -5/0/+5 dB. '
              'Both test source recordings are excluded from model fitting AND inner threshold calibration. '
              'Each positive is owner waveform + gain-scaled interferer; its paired negative is the '
              'same scaled interferer without owner. A single gain is applied to both channels, '
              'preserving each recorded source\'s channel relationship. No waveforms are saved.', '',
              'SNR refers to two-channel recorded-source power on the owner source\'s telemetry-active '
              'frames. Those recordings contain ambience; they are not isolated clean source stems. '
              'Evaluate only those owner-active positions, paired identically for negatives. '
              'Thus this is an activity-selected source-injection test, not independently annotated '
              'overlapping speech. Mixing recordings from different scenes lacks shared reverberation '
              'and does not simulate clipping, microphone nonlinearities, or pendant motion. '
              'Negatives at different SNRs are scaled copies, not independent trials.', '',
              '| SNR | Arm | Source-presence recall | Owner-absent acceptance | TP / FP (652/class) |',
              '|---|---|---:|---:|---:|']
    aggregate = {}
    for snr in m['mixture_config']['snr_db']:
        captures = [r for r in m['results'].values() if r['snr_db'] == snr]
        aggregate[snr] = {}
        for arm in m['mixture_config']['arms']:
            tp = sum(r['arms'][arm]['tp'] for r in captures)
            fp = sum(r['arms'][arm]['fp'] for r in captures)
            pn = sum(r['arms'][arm]['owner_n'] for r in captures)
            nn = sum(r['arms'][arm]['other_n'] for r in captures)
            aggregate[snr][arm] = (tp / pn, fp / nn)
            lines.append(f'| {snr:+d} dB | {arm} | {pct(tp / pn)} | {pct(fp / nn)} | {tp} / {fp} |')
    lines += ['', 'Predeclared mixture screen requires >=5 pp recall gain at BOTH -5 and 0 dB, '
              'without worse owner-absent acceptance than causal broad ratios, and <=5% '
              'owner-absent acceptance per SNR. **FAIL:** template_mean gains 14.0 / 13.5 pp recall '
              'but absent-owner acceptance rises from 0/652 to 6/652 at each SNR. '
              'Zero observed control errors does not establish a zero true false-positive rate.', '',
              '### Every mixture pair', '',
              '| Owner | Interferer | SNR | Arm | Recall | Absent-owner acceptance |',
              '|---|---|---:|---|---:|---:|']
    for r in m['results'].values():
        for arm, v in r['arms'].items():
            lines.append(f"| {r['owner']} | {r['interferer']} | {r['snr_db']:+d} | {arm} | {pct(v['recall'])} | {pct(v['false_owner'])} |")
    lines += ['', '## Next direction within the fixed hardware', '',
              'Keep this small spatial matcher as an experimental acoustic prior, not a final tagger. '
              'The materially different next candidate is enrollment-conditioned FRAME-LEVEL target '
              'speaker detection / target speaker extraction, evaluated before transcription. '
              'It uses continuous acoustics and a longer enrollment reference, rather than making '
              'an independent voiceprint cosine decision on every short turn. Combine with spatial '
              'evidence by a measured trained model, not an unvalidated AND/OR rule. '
              'A prior Resemblyzer failure does not prove all neural target-conditioned models fail.', '',
              'Use multi-label owner-present / other-present / noise states so overlap is not forced '
              'into one speaker. Detecting owner presence is NOT proof that all words in a mixed '
              'frame are owner words. Preserve both original channels; extracted audio is a derived '
              'hypothesis, never replacement evidence. Evaluate target-ABSENT mixtures, similar-voice '
              'friends, music/singing, recorded-owner playback and speaker changes. Test buffered '
              'lookahead as a separate latency/accuracy condition rather than silently requiring '
              'instantaneous ESP32 tagging. No such neural model was installed or run here.', '',
              '### Verified research leads (read 2026-10-26; NOT measured on Brain2)', '',
              '- [Personal VAD 2.0 paper](https://arxiv.org/html/2204.03793v2): target-conditioned '
              'streaming frame classification, with speaker conditioning and Conformer context. '
              'Original evaluation uses internal speech-query and concatenated datasets, not this '
              'pendant or proof of real-overlap safety; it notes similar-voice errors.',
              '- [REAL-TSE baseline](https://github.com/REAL-TSE/wesep-real-tse): BSRNN target '
              'speaker extraction, causal/noncausal variants, embedding and contextual reference '
              'features. Repository links pretrained checkpoints and mixture+enrollment inference. '
              'Checkpoint download, compatibility, license and Brain2 performance are not verified here.',
              '- [Positive/negative enrollment TSE](https://github.com/xu-shitong/TSE-through-Positive-Negative-Enroll): '
              'compares noisy target-present and target-absent enrollment references; official '
              'NeurIPS 2025 implementation links checkpoints. A possible way to condition on the '
              'wearer despite noisy enrollment, not a proven pendant solution.', '',
              '## Limitations and verification', '',
              '- Same legacy-label selection and one-campaign caveats as run03/REPORT.md. '
              'Pred=none excluded, missing audio/marked overlap excluded, unmarked decisions assumed '
              'correct. REC_0013 negatives include noise. Real street/music/overlap still unscored.',
              '- Fixed-size class-conditional spatial templates are not proof of speaker identity. '
              'A different source with a matching acoustic path may pass. No audio-only method '
              'can guarantee identity if competing physical inputs produce indistinguishable channels.',
              '- 17 deterministic tests pass. Source SHA-256 rechecks pass. Presence runs '
              'presence01/presence02 are compared byte-for-byte separately; mixture outputs retain '
              'all per-frame scores, frozen thresholds, source exclusions and actual component SNR.',
              '- No paid APIs, dependency installation, parent changes, audio gating, or firmware changes.',
              '- Reproduce from this folder using the parent .venv Python: '
              '`presence.py <new-presence-directory>`, `mixtures.py <new-mixture-directory>`, '
              'then `presence_report.py <presence-directory> <mixture-directory>`. '
              'Every output directory must be new and inside this experiment folder.', '']
    out.write_text('\n'.join(lines), encoding='utf-8')
    print(out)


if __name__ == '__main__':
    main()
