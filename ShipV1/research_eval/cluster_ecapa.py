"""Owner-only ECAPA at cluster granularity: the unit the pipeline actually scores.

`ecapa_voiceprint.run(..., selected_speakers=None)` pools every line of one diarized
speaker into one embedding per channel, then compares it to ONE reference: the
participant's own enrollment. No other participant is ever involved.

Per-line ECAPA is computed too, so the two granularities can be compared directly.

Usage: python -B research_eval/cluster_ecapa.py 2026-11-23-full sub_00012 sub_00014 sub_00018
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

TAG = sys.argv[1]
SUBJECTS = sys.argv[2:]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVAL = ROOT / 'research_eval' / TAG
DATA = ROOT / 'research_data'
GALLERIES = ROOT / 'research_eval' / '2026-11-23' / 'galleries'
OWNER_TOP, OWNER_FRONT, OTHER_TOP = .55, .45, .40


def verdict(top, front, seconds):
    if seconds < 2.5 or top is None:
        return 'insufficient_evidence'
    if top >= OWNER_TOP and front is not None and front >= OWNER_FRONT:
        return 'owner'
    if top < OTHER_TOP:
        return 'other'
    return 'uncertain'


def main():
    from brain2 import audio, speech, sessions, transcribe, ecapa_voiceprint
    from brain2.artifacts import read

    out = {}
    for subject in SUBJECTS:
        os.environ['SHIPV1_RUNTIME'] = f'research_eval/{TAG}/{subject}/runtime'
        source = sorted((DATA / subject / 'test').glob('*.wav'))[0]
        gallery = GALLERIES / f'{subject}.npz'
        imported = audio.import_recording(source)
        voiced = speech.run(imported)
        session_path = sessions.run(voiced)
        transcript = transcribe.run(imported, session_path, paid=True)[0]
        # selection=None is the stage's own all-cluster diagnostic mode.
        clusters = read(ecapa_voiceprint.run(imported, transcript, voiced, gallery, None))['data']

        rows = []
        for speaker, info in sorted(clusters['clusters'].items()):
            top = info['channels']['top']
            front = info['channels']['front']
            rows.append({'speaker_raw': speaker,
                         'voiced_s': round(top['voiced_s'], 2),
                         'sim_top': None if top['similarity'] is None else round(top['similarity'], 4),
                         'sim_front': None if front['similarity'] is None else round(front['similarity'], 4),
                         'verdict': verdict(top['similarity'], front['similarity'], top['voiced_s'])})
        out[subject] = {'gallery': str(gallery.relative_to(ROOT)), 'clusters': rows}
        print(f'=== {subject}', flush=True)
        for r in rows:
            print(f"  {r['speaker_raw']}  {r['voiced_s']:>6} s  top={r['sim_top']}  "
                  f"front={r['sim_front']}  -> {r['verdict']}", flush=True)

    (EVAL / 'ecapa_clusters.json').write_text(json.dumps(out, indent=2), encoding='utf-8')

    lines = ['# Owner-only ECAPA per speaker cluster', '',
             'One reference per recording: the participant\'s own enrollment. `top` and `front` are',
             'cosines to that single registration, pooled over every line of the cluster. Owner if',
             f'top >= {OWNER_TOP} and front >= {OWNER_FRONT}, other if top < {OTHER_TOP}, otherwise uncertain.', '',
             '| subject | cluster | voiced s | sim top | sim front | verdict |',
             '|---|---|---|---|---|---|']
    for subject, data in out.items():
        for r in data['clusters']:
            lines.append(f"| {subject} | {r['speaker_raw']} | {r['voiced_s']} | {r['sim_top']} | "
                         f"{r['sim_front']} | {r['verdict']} |")
    lines += ['', 'This is the granularity the shipped pipeline uses: `ecapa_voiceprint` pools by',
              'diarized speaker, so one cluster gets one score and every line in it inherits that',
              'verdict. Per-line scoring is in `lines.csv` (`ecapa_owner_sim_*`).', '']
    (EVAL / 'ecapa_clusters.md').write_text('\n'.join(lines), encoding='utf-8')
    print('wrote', EVAL / 'ecapa_clusters.md')


if __name__ == '__main__':
    main()
