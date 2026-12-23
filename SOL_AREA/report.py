"""Write a measured smoke-test report from immutable experiment outputs."""
import argparse
import json
from pathlib import Path

from experiment import HERE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_directory', type=Path)
    args = parser.parse_args()
    directory = args.run_directory.resolve()
    assert directory.is_relative_to(HERE)
    output = directory / 'REPORT.md'
    assert not output.exists(), 'Keep existing reports immutable'
    r = json.loads((directory / 'results.json').read_text(encoding='utf-8'))
    test, dev = r['classification']['test'], r['classification']['dev']
    owner, friend = r['synthetic_extraction']['owner'], r['synthetic_extraction']['friend']
    avg_rtf = sum(r['inference_seconds'].values()) / (6 * len(r['inference_seconds']))
    lines = [
        '# [SOL] Frozen shared-model enrollment smoke test', '',
        '## Outcome', '',
        '**Reference-conditioned extraction demonstrated on one controlled mixture; '
        'reliable owner tagging NOT demonstrated. No model weights were trained or updated.**', '',
        f'- Model: {r["model_parameters"]:,} parameters, 7.7 MB pretrained checkpoint, CPU inference.',
        '- The same mixture and the same model produce different target speakers when only '
        'the reference pair is changed. This supports shared-model personalization by references, '
        'rather than training a separate network for each user.',
        '- Primary >=85%-recall / <=5%-false-owner screen FAILS. AUC on one test pair is high, '
        'but its threshold does not transfer from the dev pair.', '',
        '## What was actually tested', '',
        'Official improved monaural model from "Target Speaker Extraction through Comparing '
        'Noisy Positive and Negative Audio Enrollments". This small model requires TWO references: '
        'a target-present positive reference and a target-absent negative reference. '
        'It is not a single-reference Personal VAD model and does not directly output owner probabilities.', '',
        '- Owner reference: corpus/ENROLL_hindi_3398.wav, 10-13 s, copied into this lab.',
        '- Friend reference: REC_0006_2645.wav, 18-21 s, 55/60 telemetry-active frames.',
        '- Owner-positive reference is owner clip + a 10 dB-lower friend component; '
        'its negative reference is the same friend component. Reverse roles for the friend control. '
        'These paired enrollment mixtures are synthetic, not an ordinary one-clip setup experience.',
        '- Development: owner REC_0007_2651 at 1-7 s, laptop REC_0003_430990 at 10-16 s.',
        '- Test: owner REC_0002_229250 at 5-11 s, friend REC_0006_2645 at 8-14 s.',
        '- Test owner recording is different from enrollment. Friend reference and test spans '
        'do not overlap but come from the SAME recording/person: a favorable known-interferer '
        'condition, not unseen-friend generalization.',
        '- Existing stereo WAVs are resampled from 48 to 16 kHz using the TOP channel only; '
        'no channel summation or hardware change. Original stereo evidence stays intact.', '',
        '## Frozen-threshold tagging screen', '',
        'For this diagnostic only, score each 50 ms frame by extracted/input energy retention '
        '(a model-dependent relative ratio, NOT an absolute microphone loudness rule). '
        'Choose threshold solely from dev negative-active frames with <=5% empirical acceptance. '
        'No test labels choose the threshold. Such retention is not a calibrated identity score.', '',
        f'Threshold: **{r["threshold_retention_db"]:.6f} dB**. Higher retention is accepted.', '',
        '| Split | Owner frames | Owner accepted | Owner recall | Negative frames | False owners | False-owner rate | AUC |',
        '|---|---:|---:|---:|---:|---:|---:|---:|']
    for name, d in [('dev', dev), ('test', test)]:
        lines.append(f'| {name} | {d["owner_frames"]} | {d["tp"]} | {100*d["owner_recall"]:.2f}% | '
                     f'{d["negative_frames"]} | {d["fp"]} | {100*d["false_owner"]:.2f}% | {d["auc"]:.3f} |')
    lines += ['', 'The laptop dev condition receives high retained output even with the owner absent. '
              'Its threshold suppresses owner acceptance. Test AUC alone would conceal this failure. '
              'The 0 observed test false owners are only 68 highly correlated 50 ms frames, '
              'not evidence of a zero true false-owner rate.', '',
              '## Synthetic same-mixture reference-swap control', '',
              'Add the two 6 s test recordings at equal whole-clip recorded-component power. '
              'Inputs include their original ambient noise and pauses; references are not clean '
              'isolated speech stems. SI-SDR measures similarity to each known injected recording '
              'component, not word correctness or real overlapping-street accuracy.', '',
              '| Requested reference | SI-SDR vs owner | SI-SDR vs friend | Improvement for requested component |',
              '|---|---:|---:|---:|',
              f'| owner | {owner["si_sdr_vs_owner_db"]:+.2f} dB | {owner["si_sdr_vs_other_db"]:+.2f} dB | {owner["owner_si_sdr_improvement_db"]:+.2f} dB |',
              f'| friend | {friend["si_sdr_vs_owner_db"]:+.2f} dB | {friend["si_sdr_vs_other_db"]:+.2f} dB | {friend["other_si_sdr_improvement_db"]:+.2f} dB |', '',
              'Both requested components exceed the predeclared +3 dB extraction-improvement '
              'screen on this one constructed mixture. That narrow success does not override '
              'the failed tagging screen or establish public-product reliability.', '',
              'Listen locally (derived hypotheses, not replacement evidence):', '',
              '- `overlap.input.wav` — the exact common input.',
              '- `overlap__reference_owner.extracted.wav` — owner requested.',
              '- `overlap__reference_friend.extracted.wav` — friend requested.',
              '- `overlap.owner_component.wav` / `overlap.other_component.wav` — known injected components.', '',
              'No listening judgment is claimed by SOL; the measured comparison is waveform SI-SDR.', '',
              '## Earlier failed attempt retained', '',
              'run01 used a noise-only negative reference plus a weak friend reference (17/60 '
              'active frames). Owner extraction improved +3.20 dB, but asking for the friend still '
              'produced owner-favored output. Its dev-frozen test recall was 1/46 (2.17%). '
              'The follow-up was declared in TRACKER.md before execution; neither attempt is hidden. '
              'This is an exploratory sensitivity study, not a preregistered independent model comparison.', '',
              '## No per-user training: execution proof', '',
              f'- Model-state SHA-256 before: `{r["model_state_sha256_before"]}`.',
              f'- Model-state SHA-256 after: `{r["model_state_sha256_after"]}`.',
              '- Hashes are identical, all parameters require_grad=False, model.eval(), '
              'torch.inference_mode(), and there is no optimizer or training loop.',
              '- Enrollment changes only the computed conditioning representation. '
              'The 1.88M weights are shared between both requested identities.',
              f'- Source WAV and telemetry SHA-256 rechecks unchanged: **{r["source_unchanged"]}**.',
              f'- Torch {r["torch_version"]}; average end-to-end inference RTF {avg_rtf:.2f} '
              '(CPU seconds / audio seconds, includes re-encoding references each call). '
              'No phone or ESP32 speed claim; reference caching was not optimized.', '',
              '## Product implications / next step', '',
              '1. Shared pretrained weights plus enrollment can select a speaker in this small '
              'controlled test. No millions-of-users retraining requirement was introduced.',
              '2. This architecture also needs a non-target reference and was tested with a '
              'same-recording known friend. Do not claim the simpler single-reference product '
              'setup is validated. Test an actual single-reference personal VAD or TSE model next.',
              '3. Extracted audio energy is NOT owner activity probability. Target-ABSENT '
              'training/evaluation and calibrated identity/activity outputs are necessary before '
              'tagging memory input. Do not fix this by tuning on the test clips.',
              '4. Require new-session and new-friend testing, similar-voice negatives, music, '
              'natural overlaps, short interjections, and boundary-level attribution. '
              'Detecting owner presence alone cannot assign every mixed word to the owner.',
              '5. Model license is restrictive/non-commercial (CC-BY-NC-ND-4.0 on the checkpoint '
              'card, non-commercial USEF-derived code). It is not cleared for a commercial '
              'public product. Use research results to choose a deployable model/license, '
              'not to silently ship this checkpoint.', '',
              '## Provenance and reproduction', '',
              '- `manifest.json`: copied inputs and pinned code/download SHA-256 values.',
              '- `config.json`: all settings; results.json stores the executed configuration.',
              '- Model checkpoint SHA-256: `b609e3c0a32cb679af37fbebc61962c6ac7dac3de218a56fcae1c5dbe9586d7a`.',
              '- Official implementation: https://github.com/xu-shitong/TSE-through-Positive-Negative-Enroll '
              '(commit c8fb49bdd2a25f0753563b2884fd49c2a35ee8e6).',
              '- Model: https://huggingface.co/ShitongXu/TSE-Pos-Neg-Enroll '
              '(revision 86f664b56ca0e315475d3579f54e407e0470ee32).',
              '- From SOL_AREA: `..\\.venv\\Scripts\\python.exe -B -m unittest test_experiment -v`.',
              '- Run into a NEW directory: `..\\.venv\\Scripts\\python.exe -B experiment.py run run04`.',
              '- Add report: `..\\.venv\\Scripts\\python.exe -B report.py run04`.',
              '- All downloaded packages/caches stay under SOL_AREA. Parent environment, '
              'firmware, captures, labels and other agents\' folders were not modified. '
              'Only explicitly authorized [SOL] entries were appended to root TRACKER.md.', '']
    output.write_text('\n'.join(lines), encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
