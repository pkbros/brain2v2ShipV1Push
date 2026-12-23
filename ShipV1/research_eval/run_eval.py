"""Isolated research-data evaluation. Reads research_data/, writes ONLY under research_eval/.

Runs the real stage graph (import -> Silero VAD -> sessions -> both ARGON arms ->
V3 -> V4 -> comparison) with an isolated SHIPV1_RUNTIME so the main .runtime and
brain2.db are untouched. No store.index, no paid calls, no network.

Turns are pseudo-turns built from VAD (no ASR): an audio-only arm. Turn text is
empty by construction, so this measures spatial attribution, never transcription.

Usage:  python -B research_eval/run_eval.py 2026-11-23 sub_00012 sub_00016 sub_00019
"""
import json
import os
import sys
import wave
from pathlib import Path

TAG = sys.argv[1]
SUBJECTS = sys.argv[2:]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVAL = ROOT / 'research_eval' / TAG
DATA = ROOT / 'research_data'
BUNDLE = ROOT / '.runtime' / 'models' / '9297943e4408a4b11ab0d8e2937521b81776fd7899821f71ab64ec4bf551f06a.json'

ARM_DIR = {}


def use_runtime(subject):
    """Point every stage cache at this subject's own folder (must stay inside ShipV1)."""
    rel = f'research_eval/{TAG}/{subject}/runtime'
    os.environ['SHIPV1_RUNTIME'] = rel
    import brain2.config as config
    path = config.runtime()
    assert str(path).startswith(str(ROOT / 'research_eval')), path
    return path


def test_file(subject):
    files = sorted((DATA / subject / 'test').glob('*.wav'))
    if not files:
        raise SystemExit(f'no test wav for {subject}')
    return files[0]


def enroll_file(subject):
    files = sorted((DATA / subject / 'enroll').glob('*.wav'))
    if not files:
        raise SystemExit(f'no enroll wav for {subject}')
    return files[0]


def epoch_from_name(path):
    parts = path.stem.split('_')
    for p in parts:
        if p.isdigit() and len(p) >= 13:
            return int(p)
    return None


def wav_info(path):
    with wave.open(str(path), 'rb') as w:
        return (w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes())


# ----------------------------------------------------------------- enrollment
def gallery_from_enroll(path, out_path, encoder):
    """Same 3 s / 1.5 s window policy as ecapa_enrollment, single source."""
    import numpy as np
    from brain2.ecapa_enrollment import waveform, selected_windows
    audio = waveform(path)
    embs, offsets = [], []
    for off, x in selected_windows(audio, None):
        embs.append(encoder.embed(x).tolist())
        offsets.append(off / 16000)
    matrix = np.array(embs, dtype=float)
    centroid = matrix.mean(axis=0)
    centroid /= np.linalg.norm(centroid)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open('wb') as f:
        import io
        buf = io.BytesIO()
        np.savez(buf, centroid=centroid, embs=matrix, srcs=np.array([path.name] * len(embs)),
                 backend=np.array(['ecapa-pure-torch']))
        f.write(buf.getvalue())
    return {'file': path.name, 'duration_s': round(len(audio) / 16000, 2),
            'windows': len(embs), 'window_offsets_s': offsets}


# ------------------------------------------------------------------- turns
def pseudo_turns(session, gap_ms=600):
    """Audio-only turns: merge VAD maps closer than gap_ms. No text, no diarization."""
    from brain2.artifacts import digest
    turns, cur = [], None
    for m in session['maps']:
        if cur and m['start_ms'] - cur['end_ms'] <= gap_ms:
            cur['end_ms'] = m['end_ms']
            cur['merged_end_ms'] = m['merged_end_ms']
        else:
            if cur:
                turns.append(cur)
            cur = {'start_ms': m['start_ms'], 'end_ms': m['end_ms'],
                   'merged_start_ms': m['merged_start_ms'], 'merged_end_ms': m['merged_end_ms']}
    if cur:
        turns.append(cur)
    out = []
    for t in turns:
        out.append({'id': digest([session['id'], t['start_ms'], t['end_ms'], 'pseudo'])[:24],
                    'speaker_raw': 'spk_1', 'text': '', 'audibility': 'clear',
                    'merged_start_ms': t['merged_start_ms'], 'merged_end_ms': t['merged_end_ms'],
                    'source_spans': [{'start_ms': t['start_ms'], 'end_ms': t['end_ms']}],
                    'start_ms': t['start_ms'], 'end_ms': t['end_ms']})
    return out


def write_pseudo_transcript(recording, session, turns, path):
    from brain2.artifacts import digest, write
    body = {'recording_id': recording['recording_id'], 'session_id': session['id'],
            'summary': 'audio-only pseudo-turns from VAD; no ASR run',
            'segments': turns, 'model': 'none-vad-pseudo-turns'}
    return write(path, {'schema_version': 1, 'stage': 'transcribe.pseudo', 'id': digest(body),
                        'inputs': {'session': session['id'], 'policy': 'vad-pseudo-turns'},
                        'data': body})


# ------------------------------------------------------------------- scoring
def count_labels(segments):
    counts = {}
    for s in segments:
        counts[s['owner_label']] = counts.get(s['owner_label'], 0) + 1
    return counts


def flag_counts(segments):
    counts = {}
    for s in segments:
        for f in s['flags']:
            counts[f] = counts.get(f, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def main():
    import numpy as np
    from brain2 import audio, speech, sessions, detectors, attribution_v3, attribution_v4, comparison
    from brain2.artifacts import read
    from brain2.ecapa import Encoder
    import brain2.ecapa as ecapa
    from brain2.voiceprint import read_channels

    all_subjects = sorted(p.name for p in DATA.iterdir() if p.is_dir() and p.name.startswith('sub_'))
    all_subjects = [s for s in all_subjects if (DATA / s / 'enroll').is_dir() and list((DATA / s / 'enroll').glob('*.wav'))]
    print(f'enrolled subjects: {all_subjects}', flush=True)

    # One encoder reused everywhere; galleries built once in the tag folder.
    encoder = Encoder()
    galleries, enroll_meta = {}, {}
    for subject in all_subjects:
        out = EVAL / 'galleries' / f'{subject}.npz'
        if not out.exists():
            enroll_meta[subject] = gallery_from_enroll(enroll_file(subject), out, encoder)
        else:
            enroll_meta[subject] = {'file': enroll_file(subject).name, 'reused': True}
            print(f'gallery reused: {subject}', flush=True)
        with np.load(out, allow_pickle=False) as g:
            c = np.asarray(g['centroid'], dtype=float)
        galleries[subject] = c / np.linalg.norm(c)
    (EVAL / 'galleries' / 'enroll.json').write_text(json.dumps(enroll_meta, indent=2), encoding='utf-8')

    index = []
    for subject in SUBJECTS:
        print(f'=== {subject}', flush=True)
        runtime_dir = use_runtime(subject)
        out_dir = EVAL / subject
        out_dir.mkdir(parents=True, exist_ok=True)
        source = test_file(subject)

        imported = audio.import_recording(source, wall_start_ms=epoch_from_name(source))
        rec = read(imported)['data']
        voiced = speech.run(imported)
        session_path = sessions.run(voiced)
        speech_data = read(voiced)['data']
        session_data = read(session_path)['data']
        arms = {c: detectors.run(imported, BUNDLE, c) for c in
                ('argon_t8_edge_bilateral_0ms', 'argon_anchored_lookahead150ms')}
        print('  stages: import/vad/sessions/detectors done', flush=True)

        # ECAPA speaker identification against all 9 enrolled subjects.
        channels = read_channels(rec['source'])
        probs = speech_data['probabilities']
        from brain2.voiceprint import voiced_intervals
        wholevoiced = voiced_intervals([{'start_ms': 0, 'end_ms': rec['duration_ms']}], probs, .40)
        id_result = {'true_subject': subject, 'channels': {}}
        for name, signal in channels.items():
            x = ecapa.extract_normalized(signal, wholevoiced)
            v = encoder.embed(x)
            scores = {s: float(v @ galleries[s]) for s in galleries}
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            id_result['channels'][name] = {
                'voiced_s': round(len(x) / 16000, 2),
                'predicted': ranked[0][0],
                'correct': ranked[0][0] == subject,
                'rank_of_true': [s for s, _ in ranked].index(subject) + 1,
                'margin_best_minus_second': round(ranked[0][1] - ranked[1][1], 4),
                'cosine': {k: round(v_, 4) for k, v_ in ranked}}
        print(f"  ecapa front={id_result['channels']['front']['predicted']} "
              f"top={id_result['channels']['top']['predicted']}", flush=True)

        per_session = []
        for session in session_data['sessions']:
            turns = pseudo_turns(session)
            if not turns:
                continue
            tpath = write_pseudo_transcript(rec, session, turns, runtime_dir / 'artifacts' / 'pseudo' /
                                           f"{session['id']}.json")
            arm_out = {}
            for c, det in arms.items():
                v3 = attribution_v3.run(imported, tpath, det, voiced)
                v4 = attribution_v4.run(v3)
                arm_out[c] = v4
            a, b = (arm_out[k] for k in arms)
            cmp_path = comparison.run(a, b)
            a3, b3 = read(a)['data'], read(b)['data']
            by_id3 = {s['id']: s for s in a3['segments']}
            agree = sum(1 for s in b3['segments'] if s['owner_label'] == by_id3[s['id']]['owner_label'])
            per_session.append({
                'session_id': session['id'],
                'start_ms': session['start_ms'], 'end_ms': session['end_ms'],
                'voiced_s': round(session['merged_duration_ms'] / 1000, 2),
                'turns': len(a3['segments']),
                'arm_a': {'candidate': a3['candidate'], 'labels': count_labels(a3['segments']),
                          'flags': flag_counts(a3['segments']),
                          'mean_owner_share': round(float(np.mean([
                              s['owner_share'] for s in a3['segments'] if s['owner_share'] is not None] or [0])), 4)},
                'arm_b': {'candidate': b3['candidate'], 'labels': count_labels(b3['segments']),
                          'flags': flag_counts(b3['segments']),
                          'mean_owner_share': round(float(np.mean([
                              s['owner_share'] for s in b3['segments'] if s['owner_share'] is not None] or [0])), 4)},
                'arm_agreement': {'turns': len(b3['segments']), 'same_label': agree,
                                  'rate': round(agree / len(b3['segments']), 4) if b3['segments'] else None},
                'disagreements': len(read(cmp_path)['data']['disagreements']),
                'v4_status': {k: sum(1 for s in by_id3.values() if s['status'] == k and s['id'] in
                                     {x['id'] for x in b3['segments']}) for k in ('accepted', 'needs_review')},
            })

        totals = {'turns': 0, 'arm_a': {}, 'arm_b': {}, 'same_label': 0}
        for s in per_session:
            totals['turns'] += s['turns']
            totals['same_label'] += s['arm_agreement']['same_label']
            for arm in ('arm_a', 'arm_b'):
                for k, v in s[arm]['labels'].items():
                    totals[arm][k] = totals[arm].get(k, 0) + v
        summary = {
            'subject': subject,
            'source': str(source.relative_to(ROOT)),
            'wall_start_ms': rec.get('wall_start_ms'),
            'duration_s': round(rec['duration_ms'] / 1000, 2),
            'vad': {'spans': len(speech_data['spans']),
                    'voiced_s': round(sum(p['end_ms'] - p['start_ms'] for p in speech_data['spans']) / 1000, 2),
                    'speech_fraction': round(sum(p['end_ms'] - p['start_ms'] for p in speech_data['spans']) /
                                             rec['duration_ms'], 4)},
            'sessions': len(session_data['sessions']),
            'telemetry': rec['telemetry']['status'],
            'ecapa_closed_set_9': id_result,
            'per_session': per_session,
            'totals': totals,
            'runtime': str(runtime_dir.relative_to(ROOT)),
            'note': 'audio-only pseudo-turns (no ASR); labels are spatial attribution only; '
                    'no ground truth for who spoke, so these are behaviour counts, not accuracy.',
        }
        write_summary(out_dir, summary)
        index.append(summary)
        print(f"  turns={totals['turns']} A={totals['arm_a']} B={totals['arm_b']}", flush=True)

    (EVAL / 'index.json').write_text(json.dumps(index, indent=2), encoding='utf-8')
    print('done', flush=True)


def write_summary(out_dir, summary):
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    (out_dir / 'summary.json').write_text(text, encoding='utf-8')
    t = summary['totals']
    lines = [f"# {summary['subject']} - {summary['source']}", '',
             f"duration {summary['duration_s']} s, VAD voiced {summary['vad']['voiced_s']} s "
             f"({summary['vad']['speech_fraction'] * 100:.1f} %), {summary['sessions']} session(s), "
             f"{t['turns']} pseudo-turns, telemetry={summary['telemetry']}", '',
             '## ARGON arms (spatial only, no ASR text)', '',
             '| arm | owner | other | uncertain | noise |', '|---|---|---|---|---|']
    for arm in ('arm_a', 'arm_b'):
        c = t[arm]
        lines.append(f"| {arm} | {c.get('owner', 0)} | {c.get('other', 0)} | "
                     f"{c.get('uncertain', 0)} | {c.get('noise', 0)} |")
    lines += ['', f"Same-label agreement: {t['same_label']}/{t['turns']}", '',
              '## ECAPA closed-set (9 enrolled subjects)', '',
              '| channel | predicted | correct | true rank | cos(true) best | margin |',
              '|---|---|---|---|---|---|']
    for ch, r in summary['ecapa_closed_set_9']['channels'].items():
        best = max(r['cosine'], key=r['cosine'].get)
        lines.append(f"| {ch} | {r['predicted']} | {r['correct']} | {r['rank_of_true']} | "
                     f"{r['cosine'][summary['subject']]:.4f} (best {r['cosine'][best]:.4f}) | "
                     f"{r['margin_best_minus_second']:.4f} |")
    lines += ['', summary['note'], '']
    (out_dir / 'summary.md').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    main()
