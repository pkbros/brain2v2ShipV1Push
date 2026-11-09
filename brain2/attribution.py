"""Independent joins on exact source time: legacy duration-v1 or VAD-weighted-v2.

V2 is an offline heuristic, not calibrated identity confidence. Original words,
raw shares, detector scores and all upstream evidence remain unchanged.
"""
import math
from .artifacts import read, stage, sha_file
from .config import get

V2_DEFAULTS = {'speech_floor': .15, 'weight_power': 2., 'noise_max': .25,
               'disagree_prob': .45, 'disagree_min_frames': 4,
               'disagree_share': .15, 'short_vad_prob': .35,
               'short_ms': 1000., 'overlap_ms': 20., 'weight_epsilon': 1e-6}


def interpolate_vad(t_ms, probabilities, window_ms=32):
    """Linear interpolation between source-time VAD window centers, endpoint clamp."""
    position = t_ms / window_ms - .5
    if position <= 0:
        return float(probabilities[0])
    if position >= len(probabilities) - 1:
        return float(probabilities[-1])
    lo = math.floor(position)
    fraction = position - lo
    return float(probabilities[lo] * (1 - fraction) + probabilities[lo + 1] * fraction)


def boundary_taper(length):
    taper = [1.] * length
    if length >= 12:
        taper[:4] = [.10, .25, .50, .75]
        taper[-4:] = [.75, .50, .25, .10]
    elif length >= 6:
        taper[0] = taper[-1] = .20
    return taper


def evidence(segment, stream, settings, vad_probs=None, prev_end_ms=None):
    score = stream['scores']
    threshold = stream['threshold']
    if stream.get('frame_ms', 50) != 50:
        raise ValueError('Join requires 50 ms detector frames')
    weighted = vad_probs is not None
    options = {**V2_DEFAULTS, **settings.get('join_v2', {})}
    if weighted and (not len(vad_probs) or any(not math.isfinite(p) or not 0 <= p <= 1 for p in vad_probs)):
        raise ValueError('VAD probabilities must be a nonempty finite [0,1] array')
    owner_ms = covered_ms = 0.
    overlaps = {}
    last_end = -1
    spans = sorted(segment['source_spans'], key=lambda s: s['start_ms'])
    for span in spans:
        if not all(math.isfinite(span[k]) for k in ('start_ms', 'end_ms')) or not (
                0 <= span['start_ms'] < span['end_ms']) or span['start_ms'] < last_end:
            raise ValueError('Source spans must be finite, nonnegative and nonoverlapping')
        last_end = span['end_ms']
        for i in range(max(0, math.floor(span['start_ms'] / 50)),
                       min(len(score), math.ceil(span['end_ms'] / 50))):
            overlap = max(0, min(span['end_ms'], (i + 1) * 50) - max(span['start_ms'], i * 50))
            if overlap:
                overlaps[i] = overlaps.get(i, 0.) + overlap
    frames = sorted(overlaps)
    durations = [overlaps[i] for i in frames]
    margins = [score[i] - threshold for i in frames]
    labels = [bool(score[i] >= threshold) for i in frames]
    covered_ms = sum(durations)
    owner_ms = sum(d * own for d, own in zip(durations, labels))
    total = sum(s['end_ms'] - s['start_ms'] for s in spans)
    coverage = covered_ms / total if total else 0
    raw_share = owner_ms / covered_ms if covered_ms else None
    share = raw_share
    mean_margin = sum(margins) / len(margins) if margins else None
    probs = [interpolate_vad((i + .5) * 50, vad_probs) for i in frames] if weighted else [1.] * len(frames)
    weight_fallback = False
    weight_sum = covered_ms
    if weighted and frames:
        weights = [d * max(0., p - options['speech_floor']) ** options['weight_power'] * t
                   for d, p, t in zip(durations, probs, boundary_taper(len(frames)))]
        weight_sum = sum(weights)
        if weight_sum < options['weight_epsilon']:
            weights, weight_sum, weight_fallback = durations, covered_ms, True
        share = sum(w * own for w, own in zip(weights, labels)) / weight_sum
        mean_margin = sum(w * margin for w, margin in zip(weights, margins)) / weight_sum
    if segment['audibility'] == 'noise':
        label = 'noise'
    elif coverage < settings['min_coverage'] or share is None:
        label = 'uncertain'
    elif share >= settings['owner_share']:
        label = 'owner'
    elif share <= settings['other_share']:
        label = 'other'
    else:
        label = 'uncertain'
    flags = []
    max_vad = max(probs) if probs and weighted else None
    if weighted and frames and max_vad < options['noise_max']:
        label = 'noise'
        flags.append('low_vad_noise')
    if weighted and prev_end_ms is not None and segment['start_ms'] < prev_end_ms - options['overlap_ms']:
        # Timestamp overlap is not proof of physical speaker overlap. Abstain only.
        label = 'uncertain'
        flags.append('overlapping_segment_timestamp')
    if label == 'uncertain':
        flags.append('uncertain_attribution')
    if segment['audibility'] == 'faint':
        flags.append('faint_transcript')
    if coverage < settings['min_coverage']:
        flags.append('insufficient_detector_coverage')
    voiced = [own for own, p in zip(labels, probs) if p >= options['disagree_prob']]
    voiced_share = sum(voiced) / len(voiced) if voiced else None
    if weighted:
        if len(voiced) >= options['disagree_min_frames'] and min(voiced_share, 1 - voiced_share) >= options['disagree_share']:
            flags.append('speaker_boundary_or_mixed_presence')
        # Match the proposed 50 ms-frame count heuristic; expose both approximate
        # frame-count duration and exact cropped duration for transparent auditing.
        short_frames = [d for d, p in zip(durations, probs) if p >= options['short_vad_prob']]
        if len(short_frames) * 50 < options['short_ms'] and label == 'other':
            flags.append('short_utterance_review')
    elif labels and any(v != labels[0] for v in labels[1:]):
        # Explicit no-VAD calls retain the legacy contract for reproducible tooling.
        flags.append('speaker_boundary_or_mixed_presence')
    # Presence scores alone cannot establish simultaneous overlap.
    return {'owner_label': label, 'owner_share': share, 'coverage': coverage,
            'raw_owner_share': raw_share, 'mean_margin': mean_margin,
            'flags': flags, 'confidence_kind': 'uncalibrated_speech_weighted_share' if weighted else 'uncalibrated_time_share',
            'join_version': 'vad-weighted-v2' if weighted else 'duration-v1',
            'weight_sum': weight_sum, 'weight_fallback': weight_fallback,
            'max_vad_probability': max_vad, 'voiced_frame_count': len(voiced),
            'voiced_owner_fraction': voiced_share if weighted else None,
            'voiced_frame_duration_ms': sum(50 for p in probs if p >= options['short_vad_prob']) if weighted else None,
            'voiced_overlap_duration_ms': sum(d for d, p in zip(durations, probs) if p >= options['short_vad_prob']) if weighted else None}


def run(import_path, transcript_path, detector_path, speech_path=None):
    recording = read(import_path)['data']
    transcript, detector = read(transcript_path), read(detector_path)
    speech = read(speech_path) if speech_path is not None else None
    for obj in (transcript, detector, *([speech] if speech else [])):
        if obj['data']['recording_id'] != recording['recording_id']:
            raise ValueError('Cannot join artifacts from different recordings')
    settings = {k: get(k.upper(), default, float) for k, default in [
        ('owner_share', .65), ('other_share', .35), ('min_coverage', .9)]}
    if not 0 <= settings['other_share'] < settings['owner_share'] <= 1:
        raise ValueError('Invalid attribution share thresholds')
    settings['join_v2'] = {k: get('JOIN_' + k.upper(), default, int if k == 'disagree_min_frames' else float)
                           for k, default in V2_DEFAULTS.items()}
    options = settings['join_v2']
    if not (all(math.isfinite(v) for v in options.values()) and
            all(0 <= options[k] <= 1 for k in ('speech_floor', 'noise_max', 'disagree_prob', 'disagree_share', 'short_vad_prob')) and
            options['weight_power'] > 0 and options['disagree_min_frames'] >= 1 and
            options['short_ms'] >= 0 and options['overlap_ms'] >= 0 and options['weight_epsilon'] > 0):
        raise ValueError('Invalid v2 join configuration')
    probs = speech['data']['probabilities'] if speech else None
    if speech:
        if speech['data'].get('window_ms') != 32:
            raise ValueError('Join requires 32 ms source-time Silero probabilities')
        duration = recording.get('duration_ms')
        if duration is not None and (abs(speech['data']['duration_ms'] - duration) > .01 or len(probs) * 32 < duration):
            raise ValueError('VAD duration/coverage does not match the imported recording')

    def build():
        output = []
        prev_end = None
        # Boundaries are compared only within this transcript session, never across
        # unrelated conversations. Sort an index, retain original segment ordering.
        previous = {}
        for s in sorted(transcript['data']['segments'], key=lambda s: s['start_ms']):
            previous[s['id']] = prev_end
            prev_end = max(prev_end or 0, s['end_ms'])
        for s in transcript['data']['segments']:
            ev = evidence(s, detector['data'], settings, probs, previous[s['id']])
            if recording['telemetry']['status'] != 'validated':
                ev['flags'].append('capture_health_unverified')
            ev['status'] = 'needs_review' if ev['flags'] else 'accepted'
            output.append({**s, **ev, 'decided_by': detector['data']['candidate']})
        return {**transcript['data'], 'candidate': detector['data']['candidate'],
                'detector_artifact': detector['id'], 'segments': output,
                'speech_artifact': speech['id'] if speech else None,
                'join_version': 'vad-weighted-v2' if speech else 'duration-v1',
                'automatic_winner': None, 'summary_status': 'unverified_transcriber_summary'}

    return stage('attribution.join_v2' if speech else 'attribution.join', {'import': read(import_path)['id'],
        'transcript': transcript['id'], 'detector': detector['id'], 'settings': settings,
        'speech': speech['id'] if speech else None, 'speech_sha256': sha_file(speech_path) if speech else None}, build)
