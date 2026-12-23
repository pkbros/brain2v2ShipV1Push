"""Uncertain-only registered-voice tiebreaker; never changes locked spatial labels."""
from .artifacts import read, stage


def eligible(segment):
    return segment['owner_label'] == 'uncertain' or (segment['owner_label'] == 'other' and 'short_utterance_review' in segment['flags'])


def decide(segment, cluster, spatial_share):
    label, flags = segment['owner_label'], list(segment['flags'])
    resolved, by = label, 'spatial_locked' if not eligible(segment) else 'insufficient_ecapa_evidence'
    blocked = 'overlapping_segment_timestamp' in flags
    if eligible(segment) and not blocked and cluster:
        top, front = cluster['channels']['top'], cluster['channels']['front']
        duration, ts, fs = top['voiced_s'], top['similarity'], front['similarity']
        if duration >= 2.5 and ts is not None:
            if ts >= .55 and fs is not None and fs >= .45 and spatial_share is not None and spatial_share >= .40:
                resolved, by = 'owner', 'uncertain_resolved_by_ecapa_owner'
            elif ts < .40:
                resolved, by = 'other', 'uncertain_resolved_by_ecapa_other'
    if blocked and eligible(segment):
        by = 'blocked_overlapping_segment_timestamp'
    if resolved != label:
        flags.append('experimental_ecapa_resolution')
    return {'fused_owner_label': resolved, 'resolved_owner_label': resolved, 'resolved_by': by,
            'resolution_eligible': eligible(segment), 'fused_flags': list(dict.fromkeys(flags)),
            'fused_status': 'needs_review' if flags else 'accepted',
            'account_identity_verified': False,
            'assumption': 'Account owner is wearer; locked wearer labels are NOT biometric verification.'}


def run(joined_path, evidence_path):
    joined, voice = read(joined_path), read(evidence_path)
    if voice['data'].get('backend') != 'ecapa-pure-torch':
        raise ValueError('ECAPA thresholds cannot be applied to another embedding backend')
    if any(joined['data'][k] != voice['data'][k] for k in ('recording_id', 'session_id')):
        raise ValueError('ECAPA resolution session mismatch')

    def build():
        segments = joined['data']['segments']
        weights = {}
        for s in segments:
            if s['owner_share'] is not None and s['audibility'] != 'noise':
                p = weights.setdefault(s['speaker_raw'], [0., 0.])
                p[0] += s['owner_share'] * s['weight_sum']
                p[1] += s['weight_sum']
        shares = {k: v[0] / v[1] if v[1] else None for k, v in weights.items()}
        output = []
        for s in segments:
            c = voice['data']['clusters'].get(s['speaker_raw']) if eligible(s) else None
            decision = decide(s, c, shares.get(s['speaker_raw']))
            output.append({**s, **decision, 'spatial_wearer_label': s['owner_label'],
                           'ecapa_cluster_evidence': c, 'cluster_spatial_share': shares.get(s['speaker_raw'])})
        return {**joined['data'], 'segments': output, 'voice_artifact': voice['id'],
                'policy': 'uncertain-only; confident spatial labels locked; no automatic cross-wearer identity detection'}

    return stage('ecapa_resolution.uncertain_only', {'joined': joined['id'], 'voice': voice['id'],
        'thresholds': {'top_owner': .55, 'front_owner': .45, 'top_other_below': .40, 'anchor': .40, 'min_s': 2.5}}, build)
