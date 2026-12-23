"""Sidecar comparison only: NEVER alters either candidate's pipeline output."""
from .artifacts import read, stage


def run(joined_a, joined_b):
    a, b = read(joined_a), read(joined_b)
    if a['data']['session_id'] != b['data']['session_id']:
        raise ValueError('Cannot compare unrelated sessions')

    def build():
        left = {s['id']: s for s in a['data']['segments']}
        right = {s['id']: s for s in b['data']['segments']}
        if set(left) != set(right):
            raise ValueError('Comparison needs the same shared transcript revision')
        disagreements = []
        for key, s in left.items():
            t = right[key]
            sl, tl = s.get('fused_owner_label', s['owner_label']), t.get('fused_owner_label', t['owner_label'])
            if sl != tl:
                disagreements.append({'segment_id': key, 'source_spans': s['source_spans'],
                    'labels': {a['data']['candidate']: sl, b['data']['candidate']: tl},
                    'flag': 'candidate_disagreement'})
        return {'session_id': a['data']['session_id'], 'segments_compared': len(left),
                'disagreements': disagreements, 'manual_winner': 'not_evaluated',
                'policy': 'Comparison flags do not change either pipeline or establish correctness.'}

    return stage('comparison.sidecar', {'left': a['id'], 'right': b['id']}, build)
