"""Full research pipeline: real ASR transcript + both ARGON arms + owner-only ECAPA.

Produces a per-line table (CSV, JSON, Markdown) so a human can read each phrase and mark
which line the system got wrong.

ECAPA policy here is the same as the normal pipeline: ONE registration, the owner of the
recording. For a research file the owner is the participant who wore the pendant, so the
reference is their own enrollment, not the account owner and not the other participants.
No multi-person matching is done or reported: `other` covers every non-owner voice.

ECAPA evidence is computed for EVERY line, not only the uncertain ones, so the table shows
what the owner test says about every segment. The pipeline's own final label still comes
from `ecapa_resolution`, which only overrides eligible (uncertain) segments.

Isolation: SHIPV1_RUNTIME=research_eval/<tag>/<subject>/runtime, so the stage cache is
per-subject and the main .runtime is untouched. `store.index` is NOT called, so brain2.db
is not modified. Transcription IS a paid Vertex call (one per session), cached in the
subject runtime, so a re-run is free.

Parallelism: --parallel N runs N PROCESSES, not threads. SHIPV1_RUNTIME lives in
os.environ and is process-global, so threads would write one subject's transcript cache
into another subject's folder. Each child sets its own runtime and its own torch thread
count, so N workers cannot contend for the same cache. Rows are sorted deterministically
at the end, so the CSV is identical regardless of scheduling order.

Usage:
  python -B research_eval/full_run.py <tag> <subject> [<subject> ...] [--parallel N]
"""
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = ROOT / 'research_data'
BUNDLE = ROOT / '.runtime' / 'models' / '9297943e4408a4b11ab0d8e2937521b81776fd7899821f71ab64ec4bf551f06a.json'
ARMS = ('argon_t8_edge_bilateral_0ms', 'argon_anchored_lookahead150ms')

# ecapa_resolution.decide, restated for the diagnostic column.
OWNER_TOP, OWNER_FRONT, OWNER_SHARE, OTHER_TOP, MIN_SECONDS = .55, .45, .40, .40, 2.5

# ECAPA analysis floor, measured not guessed: truncating a signal below 0.5 s
# gives an embedding that disagrees with its own full-length version
# (cos 0.64-0.78 at 0.05-0.25 s, vs 0.93+ from 0.5 s). Below this the vector is
# also short enough to break the conv padding (<=400 samples raises outright).
MIN_EMBED_SECONDS = 0.5


def owner_verdict(segment, sim):
    """What the owner-only test would say about this line, using the pipeline thresholds."""
    top, front = sim['top'], sim['front']
    ts, fs = top['similarity'], front['similarity']
    if not top['eligible'] or ts is None:
        return 'insufficient_evidence'
    share = segment.get('owner_share')
    if ts >= OWNER_TOP and fs is not None and fs >= OWNER_FRONT and share is not None and share >= OWNER_SHARE:
        return 'owner'
    if ts < OTHER_TOP:
        return 'other'
    return 'uncertain'


def process_file(job):
    """Run the whole graph for one test file. Self-contained so it can run in a child process."""
    tag, subject, source_str = job
    import numpy as np
    from brain2 import audio, speech, sessions, detectors, transcribe, attribution_v3, attribution_v4
    from brain2 import ecapa_voiceprint, ecapa_resolution, comparison
    from brain2.artifacts import read
    from brain2.ecapa import Encoder
    import brain2.ecapa as ecapa
    from brain2.ecapa_enrollment import build_subject
    from brain2.voiceprint import read_channels, voiced_intervals

    os.environ['SHIPV1_RUNTIME'] = f'research_eval/{tag}/{subject}/runtime'
    source = Path(source_str)
    eval_dir = ROOT / 'research_eval' / tag
    out = eval_dir / subject
    out.mkdir(parents=True, exist_ok=True)

    # One registration per participant, from their own enrollment recording only.
    gallery = build_subject(subject)[0]
    with np.load(gallery, allow_pickle=False) as g:
        owner = np.asarray(g['centroid'], dtype=float)
    owner /= np.linalg.norm(owner)
    encoder = Encoder()

    imported = audio.import_recording(source)
    rec = read(imported)['data']
    voiced = speech.run(imported)
    session_path = sessions.run(voiced)
    transcripts = transcribe.run(imported, session_path, paid=True)

    det = {a: detectors.run(imported, BUNDLE, a) for a in ARMS}
    probs = read(voiced)['data']['probabilities']
    channels = read_channels(rec['source'])

    rows, per_arm = [], {}
    for transcript in transcripts:
        arm_paths = {}
        for a in ARMS:
            v3 = attribution_v3.run(imported, transcript, det[a], voiced)
            v4 = attribution_v4.run(v3)
            needed = {s['speaker_raw'] for s in read(v4)['data']['segments']
                      if ecapa_resolution.eligible(s) and 'overlapping_segment_timestamp' not in s['flags']}
            voice = ecapa_voiceprint.run(imported, transcript, voiced, gallery, needed)
            final = ecapa_resolution.run(v4, voice)
            arm_paths[a] = {'v3': v3, 'v4': v4, 'voice': voice, 'final': final}

        cmp_path = comparison.run(arm_paths[ARMS[0]]['final'], arm_paths[ARMS[1]]['final'])
        a_seg = {s['id']: s for s in read(arm_paths[ARMS[0]]['final'])['data']['segments']}
        b_seg = {s['id']: s for s in read(arm_paths[ARMS[1]]['final'])['data']['segments']}
        trans = read(transcript)['data']

        for s in sorted(trans['segments'], key=lambda x: x['start_ms']):
            intervals = voiced_intervals(s['source_spans'], probs, .40)
            sim = {}
            for name, sig in channels.items():
                x = ecapa.extract_normalized(sig, intervals)
                secs = len(x) / 16000
                # Similarity is computed for every line with enough voiced audio to
                # yield a stable embedding; the pipeline's 2.5 s eligibility is
                # reported separately, never faked.
                computable = secs >= MIN_EMBED_SECONDS and bool(np.any(x))
                sim[name] = {'voiced_s': round(secs, 2), 'eligible': secs >= MIN_SECONDS,
                             'similarity': round(float(encoder.embed(x) @ owner), 4) if computable else None}
            row = {'subject': subject,
                   'source': source.name,
                   'start_s': round(s['start_ms'] / 1000, 2), 'end_s': round(s['end_ms'] / 1000, 2),
                   'speaker_raw': s['speaker_raw'], 'audibility': s['audibility'],
                   'text': s['text']}
            for a, tagA in zip(ARMS, ('A', 'B')):
                g = (a_seg if a == ARMS[0] else b_seg)[s['id']]
                row[f'{tagA}_owner_label'] = g['owner_label']
                row[f'{tagA}_fused'] = g['fused_owner_label']
                row[f'{tagA}_resolved_by'] = g['resolved_by']
                row[f'{tagA}_owner_share'] = None if g['owner_share'] is None else round(g['owner_share'], 3)
                row[f'{tagA}_coverage'] = None if g.get('coverage') is None else round(g['coverage'], 3)
                row[f'{tagA}_flags'] = ';'.join(g['flags'])
                row[f'ecapa_owner_verdict_{tagA}'] = owner_verdict(g, sim)
            row['A_vs_B'] = 'same' if a_seg[s['id']]['owner_label'] == b_seg[s['id']]['owner_label'] else 'differ'
            row['ecapa_voiced_s'] = sim['top']['voiced_s']
            row['ecapa_owner_sim_front'] = sim['front']['similarity']
            row['ecapa_owner_sim_top'] = sim['top']['similarity']
            row['your_verdict'] = ''
            row['actually_wearer'] = ''
            rows.append(row)

        per_arm[trans['session_id']] = {
            'transcript': Path(transcript).name,
            'segments': len(trans['segments']),
            'disagreements_between_arms': len(read(cmp_path)['data']['disagreements']),
            'summary_text': trans['summary'],
            'owner_gallery': str(gallery.relative_to(ROOT)),
            'artifacts': {a: {k: Path(v).name for k, v in arm_paths[a].items()} for a in ARMS},
        }

    write_outputs(out, subject, source, rec, rows, per_arm)
    return {'subject': subject, 'source': source.name, 'lines': len(rows)}


def write_outputs(out, subject, source, rec, rows, per_arm):
    """One set of outputs per test file; a subject with two chunks keeps both."""
    stem = source.stem
    (out / f'{stem}.lines.json').write_text(json.dumps({'subject': subject,
                                                'source': str(source.relative_to(ROOT)),
                                                'duration_s': round(rec['duration_ms'] / 1000, 2),
                                                'sessions': per_arm, 'lines': rows}, indent=2,
                                               ensure_ascii=False), encoding='utf-8')
    with (out / f'{stem}.lines.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    md = [f'# {subject} - full pipeline, line by line', '',
          f'Audio: `{source.relative_to(ROOT)}` ({rec["duration_ms"] / 1000:.1f} s)', '',
          '`A` = argon_t8_edge_bilateral_0ms, `B` = argon_anchored_lookahead150ms. '
          '`fused` is the final label after the owner-only ECAPA resolution. '
          '`ecapa` columns are the owner test for that one line: similarity of the line to '
          f'**this participant\'s own enrollment only** (owner if top >= {OWNER_TOP} and front >= '
          f'{OWNER_FRONT} and spatial share >= {OWNER_SHARE}, other if top < {OTHER_TOP}). '
          'No other participant is ever compared. `insufficient_evidence` means the line had '
          f'less than {MIN_SECONDS} s of voiced audio. `sim top` is blank below '
          f'{MIN_EMBED_SECONDS} s, where an embedding is not stable enough to compare. '
          'Blank `your verdict` / `actually wearer` '
          'columns are for you to fill in `lines.csv`.', '']
    for sid, info in per_arm.items():
        md += [f'## session {sid}', '', f'>{info["summary_text"]}', '',
               f'{info["segments"]} lines, {info["disagreements_between_arms"]} A/B disagreements, '
               f'owner gallery `{info["owner_gallery"]}`', '']
    md += ['| # | start | end | spk | text | A | B | A fused | B fused | A/B | ecapa sim top | ecapa verdict A | your verdict |',
           '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for i, r in enumerate(rows, 1):
        text = (r['text'] or '').replace('|', '/').replace('\n', ' ')
        sim = '' if r['ecapa_owner_sim_top'] is None else f"{r['ecapa_owner_sim_top']:.3f}"
        md.append(f"| {i} | {r['start_s']:.1f} | {r['end_s']:.1f} | {r['speaker_raw']} | {text} | "
                  f"{r['A_owner_label']} | {r['B_owner_label']} | {r['A_fused']} | {r['B_fused']} | "
                  f"{r['A_vs_B']} | {sim} | {r['ecapa_owner_verdict_A']} |  |")
    md.append('')
    (out / f'{stem}.lines.md').write_text('\n'.join(md), encoding='utf-8')


def main():
    args = sys.argv[1:]
    parallel = 1
    if '--parallel' in args:
        i = args.index('--parallel')
        parallel = max(1, int(args[i + 1]))
        del args[i:i + 2]
    if not args:
        raise SystemExit(__doc__)
    tag, subjects = args[0], args[1:]
    eval_dir = ROOT / 'research_eval' / tag
    eval_dir.mkdir(parents=True, exist_ok=True)

    jobs = []
    for subject in subjects:
        sources = sorted((DATA / subject / 'test').glob('*.wav'))
        if not sources:
            print(f'!! {subject}: no test wav, skipped', flush=True)
            continue
        print(f'{subject}: {len(sources)} test file(s)', flush=True)
        for source in sources:
            jobs.append((tag, subject, str(source)))

    if not jobs:
        raise SystemExit('no test files found')

    # Total CPU budget is shared across workers so N processes do not oversubscribe.
    cores = os.cpu_count() or 4
    per_worker = max(2, min(6, cores // parallel))
    os.environ['SHIPV1_TORCH_THREADS'] = str(per_worker)
    print(f'{len(jobs)} file(s), parallel={parallel}, {per_worker} torch thread(s) per worker', flush=True)

    done = []
    if parallel == 1:
        for job in jobs:
            r = process_file(job)
            done.append(r)
            print(f"  {r['subject']}  {r['source']}  {r['lines']} lines", flush=True)
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(max_workers=parallel) as pool:
            futures = {pool.submit(process_file, job): job for job in jobs}
            for fut in as_completed(futures):
                try:
                    r = fut.result()
                except Exception as e:
                    job = futures[fut]
                    print(f"  FAILED {job[1]} {Path(job[2]).name}: {type(e).__name__}: {e}", flush=True)
                    continue
                done.append(r)
                print(f"  {r['subject']}  {r['source']}  {r['lines']} lines", flush=True)

    # Deterministic combined file: same order no matter which worker finished first.
    imported = {}
    for subject in subjects:
        for p in sorted((eval_dir / subject).glob('*.lines.json')):
            data = json.loads(p.read_text(encoding='utf-8'))
            imported.setdefault((subject, p.name), data)
    all_rows = []
    for (subject, _), data in sorted(imported.items()):
        all_rows.extend(data['lines'])
    if all_rows:
        out = eval_dir / 'all_lines.csv'
        with out.open('w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=list(all_rows[0]))
            w.writeheader()
            w.writerows(all_rows)
        print(f'combined -> {out} ({len(all_rows)} lines from {len(done)} file(s))', flush=True)


if __name__ == '__main__':
    main()
