"""Resumable manual-review batch; sources stay read-only and truth stays blank."""
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from brain2.artifacts import read, write, sha_file
from brain2.config import ROOT


def run(spec_path, bundle_path, destination):
    from brain2.orchestrator import run as pipeline
    from brain2.store import status
    from export_review import export, save_text
    from brain2.argon import ARMS
    folder = Path(destination).resolve()
    if not folder.is_relative_to(ROOT):
        raise ValueError('Review batch destination must remain inside ShipV1')
    spec = read(spec_path)
    bundle = read(bundle_path)
    source_hashes = []
    # Validate/hash every source before spending on transcription.
    from brain2.audio import import_recording
    for item in spec['recordings']:
        source = Path(item['wav']).resolve(strict=True)
        csv = source.with_suffix('.csv')
        if not csv.exists():
            raise ValueError(f'Missing matching CSV: {csv}')
        import_recording(source)
        source_hashes.append({'wav': str(source), 'wav_sha256': sha_file(source),
                              'csv': str(csv), 'csv_sha256': sha_file(csv)})
    write(folder / 'source_hashes.json', source_hashes)
    start = status()
    records = []
    for item, hashes in zip(spec['recordings'], source_hashes):
        source = Path(hashes['wav'])
        target = folder / source.stem
        print(f'Running {source.stem} (both frozen candidates)', file=sys.stderr, flush=True)
        try:
            write(target / 'recording_context.json', {
                'source': 'user description, 2026-10-27', 'description': item['description'],
                'label_policy': 'Description is review context, NOT supplied to detector/STT or automatically scored truth.',
                'caveat': item.get('caveat'), 'original_wav': str(source), 'original_csv': hashes['csv']})
            write(target / 'source_reference.json', hashes)
            result = pipeline(source, bundle_path, 'both', paid=True)
            review = export(result['run_manifest'], target)
            decisions = {a: read(result['detectors'][a])['data'] for a in ARMS}
            independent = hashes['wav_sha256'] in bundle['held_out']
            if independent:
                assert hashes['wav_sha256'] not in bundle['held_out'][hashes['wav_sha256']]['training_hashes']
            record = {'recording': source.stem, 'status': 'complete', 'folder': str(target),
                      'transcript_turns': review['segments'], 'disagreements': review['label_disagreements'],
                      'detector_frames': len(decisions[ARMS[0]]['scores']),
                      'evaluation_mode': 'recording-held-out' if independent else 'new-recording',
                      'sessions': len(read(result['sessions'])['data']['sessions'])}
            write(target / 'verification.json', record)
        except Exception as e:
            record = {'recording': source.stem, 'status': 'blocked', 'error': f'{type(e).__name__}: {e}'}
            print(json.dumps(record), file=sys.stderr, flush=True)
        records.append(record)
    unchanged = all(sha_file(h['wav']) == h['wav_sha256'] and sha_file(h['csv']) == h['csv_sha256']
                    for h in source_hashes)
    if not unchanged:
        raise ValueError('Source hashes changed during review batch')
    end = status()
    report = {'records': records, 'original_sources_unchanged': unchanged,
              'saved_paid_responses_before': start['saved_paid_responses'],
              'saved_paid_responses_after': end['saved_paid_responses'],
              'manual_labels': 'blank; no automatic winner or training updates'}
    # A resumable batch can append a new summary without overwriting evidence.
    from brain2.artifacts import digest
    write(folder / ('batch_summary_' + digest(report)[:12] + '.json'), report)
    lines = ['# Six-recording review batch', '',
             'Original WAV/CSV files are referenced, not copied. Predictions are not ground truth.',
             'A = causal 0 ms. B = anchored 150 ms. Models are frozen, no auto-training.', '',
             '| Recording | Status | Turns | Disagreements | Detector fit |', '|---|---|---|---|---|']
    for r in records:
        name = r['recording']
        lines.append(f'| [{name}]({name}/RESULTS.md) | {r["status"]} | {r.get("transcript_turns", "—")} | '
                     f'{r.get("disagreements", "—")} | {r.get("evaluation_mode", r.get("error", ""))} |')
    lines += ['', '## How to verify', '',
              '- Open each RESULTS.md and fill your_label in manual_review.csv, or reply with recording + turn numbers.',
              '- Use owner for the actual pendant wearer, other for non-wearer speech, noise/silence where appropriate.',
              '- Import A/B.audacity_labels.txt for transcript turns; A/B.frame_labels.txt cover the full original timeline.',
              '- Frame tracks mean wearer-like spatial evidence, NOT proof that speech is present.',
              '- Mark missed speech/noise/silence as original-time intervals in manual_intervals.csv.',
              '- Do not assume omitted transcript regions were correctly rejected. Check the original WAV.',
              '- User descriptions are saved as recording_context.json, not injected as answers.',
              '- Old REC_0004 other-only benchmark assumption conflicts with the newly reported wearer hellos at its end.',
              '  This batch does not silently reuse that assumption as ground truth.', '']
    save_text(folder / ('INDEX_' + digest(records)[:12] + '.md'), '\n'.join(lines))
    return report


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spec_json')
    parser.add_argument('model_bundle')
    parser.add_argument('destination')
    args = parser.parse_args()
    print(json.dumps(run(args.spec_json, args.model_bundle, args.destination), ensure_ascii=False, indent=2))
