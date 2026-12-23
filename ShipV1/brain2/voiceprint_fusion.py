"""Experimental fusion ablation; wearer and registered identity stay distinct.

Rules/thresholds are developer-set, not biometric calibration. Voice-derived
changes are review flagged. No recording IDs, manual truth or peer model votes.
"""
from .artifacts import read, stage, sha_file
from .config import get


def decide(spatial, cluster, cluster_spatial_share, settings):
    label = spatial['owner_label']
    duration = cluster['voiced_s'] if cluster else 0
    similarity = cluster['similarity'] if cluster else None
    eligible = similarity is not None and duration >= settings['min_s']
    voice_label = ('owner' if similarity >= settings['high'] else 'other' if similarity < settings['low'] else 'uncertain') if eligible else 'uncertain'
    fused, reason = label, 'spatial_prior_assumes_account_is_wearer'
    blocked = any(f in spatial['flags'] for f in ('multi_utterance_merged_turn', 'overlapping_segment_timestamp'))
    rescuable = label == 'uncertain' or (label == 'other' and 'short_utterance_review' in spatial['flags'])
    if label != 'noise' and eligible and similarity < settings['low'] and label in ('owner', 'uncertain'):
        fused, reason = 'other', 'voiceprint_veto_experimental'
    elif rescuable and not blocked and eligible and similarity >= settings['high'] and cluster_spatial_share is not None and cluster_spatial_share >= settings['spatial_anchor']:
        fused, reason = 'owner', 'spatial_plus_cluster_voiceprint_experimental'
    flags = list(spatial['flags'])
    if fused != label:
        flags.append('experimental_voiceprint_decision')
    if label != 'noise' and voice_label == 'uncertain':
        flags.append('account_identity_unverified')
    if label in ('owner', 'other') and voice_label in ('owner', 'other') and label != voice_label:
        flags.append('identity_spatial_disagreement')
    return {'fused_owner_label': fused, 'voiceprint_label': voice_label, 'fused_decided_by': reason,
            'fused_flags': list(dict.fromkeys(flags)), 'fused_status': 'needs_review' if flags else 'accepted',
            'account_identity_verified': False,
            'label_semantics': 'Experimental registered-account hypothesis; spatial prior assumes wearer=account, which may be false.'}


def run(joined_path, voiceprint_path):
    joined, voice = read(joined_path), read(voiceprint_path)
    if any(joined['data'][k] != voice['data'][k] for k in ('recording_id', 'session_id')):
        raise ValueError('Fusion must use the same recording and session')
    settings = {k: get('VOICE_' + key, default, float) for k, key, default in [
        ('min_s', 'FUSION_MIN_S', 3.), ('high', 'MATCH_HIGH', .78), ('low', 'MATCH_LOW', .68),
        ('spatial_anchor', 'SPATIAL_ANCHOR', .45)]}
    if not 0 <= settings['low'] < settings['high'] <= 1 or settings['min_s'] <= 0:
        raise ValueError('Invalid experimental voice thresholds')

    def build():
        segments = joined['data']['segments']
        pooled = {}
        for s in segments:
            if s['audibility'] != 'noise' and s['owner_share'] is not None:
                entry = pooled.setdefault(s['speaker_raw'], [0., 0.])
                weight = s['weight_sum']
                entry[0] += s['owner_share'] * weight
                entry[1] += weight
        shares = {speaker: numerator / denominator if denominator else None for speaker, (numerator, denominator) in pooled.items()}
        output = []
        for s in segments:
            v = voice['data']['turns'][s['id']]
            cluster = voice['data']['clusters'].get(s['speaker_raw'])
            results = {channel: decide(s, cluster['channels'][channel] if cluster else None,
                                      shares.get(s['speaker_raw']), settings) for channel in ('front', 'top')}
            output.append({**s, 'spatial_wearer_label': s['owner_label'],
                'voiceprint_evidence': v, 'cluster_voice_evidence': cluster,
                'cluster_spatial_share': shares.get(s['speaker_raw']),
                'fusion_by_channel': results, **results['front']})
        return {**joined['data'], 'segments': output, 'voiceprint_artifact': voice['id'],
                'experimental': True, 'primary_channel': 'front', 'automatic_winner': None,
                'identity_warning': 'No cross-wearer mode proven merely by ranking cluster similarities.'}

    return stage('voiceprint_fusion.proposal', {'joined': joined['id'], 'voiceprint': voice['id'],
                 'settings': settings}, build)
