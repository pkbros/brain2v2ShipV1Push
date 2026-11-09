"""Pause-guard refinement adapter. Original V3 code and labels remain frozen."""
from .artifacts import read, stage
from .config import get


def refine(segment, cutoff=.85):
    s = dict(segment)
    flags = list(s['flags'])
    fraction = s.get('voiced_owner_fraction')
    if fraction is not None and fraction >= cutoff:
        flags = [f for f in flags if f != 'multi_utterance_merged_turn']
    s.update(flags=flags, status='needs_review' if flags else 'accepted',
             join_version='v4-owner-dominant-pause-guard',
             v3_flags=list(segment['flags']), v3_status=segment['status'])
    return s


def run(joined_path):
    original = read(joined_path)
    cutoff = get('JOIN4_PAUSE_OWNER_FRACTION', .85, float)
    if not 0 <= cutoff <= 1:
        raise ValueError('Invalid voiced-owner pause cutoff')
    return stage('attribution_v4.pause_guard', {'v3_join': original['id'], 'cutoff': cutoff}, lambda: {
        **original['data'], 'segments': [refine(s, cutoff) for s in original['data']['segments']],
        'join_version': 'v4-owner-dominant-pause-guard'})
