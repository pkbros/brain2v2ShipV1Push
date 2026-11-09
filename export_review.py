"""Export a completed both-candidate run for manual listening. Never overwrites marks."""
import csv
import io
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from brain2.artifacts import read, sha_file, write
from brain2.config import ROOT


def save_text(path, text):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Review exports must remain inside ShipV1')
    if path.exists():
        if path.read_text(encoding='utf-8-sig') != text:
            raise ValueError(f'Refusing to overwrite existing review file: {path}')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def csv_text(rows):
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerows(rows)
    return out.getvalue()


def frame_labels(scores, threshold):
    """Full original timeline, including regions not selected by VAD/STT."""
    labels = []
    start = 0
    for i in range(1, len(scores) + 1):
        if i == len(scores) or (scores[i] >= threshold) != (scores[start] >= threshold):
            label = 'wearer_like' if scores[start] >= threshold else 'not_wearer_like'
            labels.append(f'{start * .05:.3f}\t{i * .05:.3f}\t{label}\n')
            start = i
    return ''.join(labels)


def export(manifest_path, destination):
    run = read(manifest_path)
    folder = Path(destination).resolve()
    if not folder.is_relative_to(ROOT):
        raise ValueError('Destination must be inside ShipV1')
    from brain2.argon import ARMS
    if set(run['pipelines']) != set(ARMS):
        raise ValueError('Need a completed both-candidate run')
    folder.mkdir(parents=True, exist_ok=True)
    combined = []
    by_candidate = {}
    for short, arm in zip(('A', 'B'), ARMS):
        streams = [read(p)['data'] for p in run['pipelines'][arm]]
        by_candidate[short] = {s['id']: s for obj in streams for s in obj['segments']}
        write(folder / f'{short}.transcript.json', {'candidate': arm, 'sessions': streams})
        detector = read(run['detectors'][arm])['data']
        write(folder / f'{short}.detector.json', detector)
        frames = [['frame', 'start_s', 'end_s', 'score', 'threshold', 'predicted_owner_presence']]
        for i, score in enumerate(detector['scores']):
            frames.append([i, f'{i * .05:.3f}', f'{(i + 1) * .05:.3f}', score,
                           detector['threshold'], int(score >= detector['threshold'])])
        save_text(folder / f'{short}.frames.csv', csv_text(frames))
        save_text(folder / f'{short}.frame_labels.txt', frame_labels(detector['scores'], detector['threshold']))
        labels = []
        for session in streams:
            for s in session['segments']:
                for span in s['source_spans']:
                    label = f'{s["id"][:8]} {s["owner_label"]} [{s["status"]}] {s["text"]}'
                    label = label.replace('\n', ' ').replace('\t', ' ')
                    labels.append(f'{span["start_ms"] / 1000:.3f}\t{span["end_ms"] / 1000:.3f}\t{label}\n')
        save_text(folder / f'{short}.audacity_labels.txt', ''.join(labels))
    rows = [['segment_id', 'source_spans_seconds', 'transcript', 'speaker_cluster',
             'A_label', 'A_owner_share', 'A_status', 'B_label', 'B_owner_share', 'B_status',
             'your_label', 'your_text_correction', 'your_notes']]
    report = ['# REC review — separate pipeline outputs', '',
              'A = argon_t8_edge_bilateral_0ms. B = argon_anchored_lookahead150ms.',
              'Owner = wearer. Other = non-wearer. Uncertain = unresolved. Shares are NOT probabilities.',
              'Times refer to the ORIGINAL WAV, not merged transcription audio.',
              'These are model predictions, not human-verified truth. No winner selected.', '',
              '| # | Source seconds | Transcript | A | B |', '|---|---|---|---|---|']
    for idx, (sid, a) in enumerate(by_candidate['A'].items(), 1):
        b = by_candidate['B'][sid]
        spans = ' + '.join(f'{s["start_ms"] / 1000:.3f}–{s["end_ms"] / 1000:.3f}' for s in a['source_spans'])
        rows.append([sid, spans, a['text'], a['speaker_raw'], a['owner_label'], a['owner_share'], a['status'],
                     b['owner_label'], b['owner_share'], b['status'], '', '', ''])
        text = a['text'].replace('|', '\\|').replace('\n', ' ')
        report.append(f'| {idx} | {spans} | {text} | {a["owner_label"]} | {b["owner_label"]} |')
        combined.append({'number': idx, 'source_seconds': spans, 'text': a['text'],
                         'A': a['owner_label'], 'B': b['owner_label']})
    # Editable ground truth is precious. Reruns never regenerate it, even if modified.
    manual = folder / 'manual_review.csv'
    if not manual.exists():
        save_text(manual, csv_text(rows))
    # Lets the reviewer mark noise/silence/missed speech outside the transcript too.
    intervals = folder / 'manual_intervals.csv'
    if not intervals.exists():
        save_text(intervals, csv_text([['start_s', 'end_s', 'your_label', 'your_notes']]))
    save_text(folder / 'RESULTS.md', '\n'.join(report) + '\n')
    write(folder / 'run_manifest.json', run)
    summary = {'review_folder': str(folder), 'segments': len(combined),
               'label_disagreements': sum(s['A'] != s['B'] for s in combined),
               'manual_winner': 'not_evaluated', 'results': combined}
    write(folder / 'comparison.json', summary)
    return summary


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run_manifest')
    p.add_argument('destination')
    args = p.parse_args()
    print(json.dumps(export(args.run_manifest, args.destination), ensure_ascii=False, indent=2))
