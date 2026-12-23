"""Experimental V3 adapter. V1/V2 implementation and artifacts remain frozen.

Generic proposed timing/VAD heuristics, not calibrated confidence. No identity
embeddings or peer-candidate decisions enter this spatial stage.
"""
import math
from . import attribution as v2
from .artifacts import read, stage, sha_file
from .config import get

DEFAULTS = {'abut_ms': 100., 'handover_probability': .80, 'handover_min_frames': 14,
            'handover_tail_probability': .30, 'handover_frames': 9, 'handover_factor': .05,
            'owner_short_ms': 750., 'sandwich_ms': 1200., 'island_voiced': .50,
            'island_low': .25, 'island_gap_frames': 7}


def frame_data(segment, stream, probabilities):
    overlaps = {}
    for span in segment['source_spans']:
        for i in range(max(0, math.floor(span['start_ms'] / 50)), min(len(stream['scores']), math.ceil(span['end_ms'] / 50))):
            d = max(0, min(span['end_ms'], (i + 1) * 50) - max(span['start_ms'], i * 50))
            if d:
                overlaps[i] = overlaps.get(i, 0.) + d
    frames = sorted(overlaps)
    return frames, [overlaps[i] for i in frames], [v2.interpolate_vad((i + .5) * 50, probabilities) for i in frames]


def merged_islands(frames, probs, options):
    """A long low-VAD run between voiced islands flags review, not speaker change."""
    seen_voice, gap_qualified, low_count, previous = False, False, 0, None
    for i, p in zip(frames, probs):
        if previous is not None and i != previous + 1:
            seen_voice, gap_qualified, low_count = False, False, 0
        previous = i
        if p >= options['island_voiced']:
            if seen_voice and gap_qualified:
                return True
            seen_voice, gap_qualified, low_count = True, False, 0
        elif p < options['island_low']:
            low_count += 1
            if seen_voice and low_count >= options['island_gap_frames']:
                gap_qualified = True
        else:
            low_count = 0
    return False


def evidence(segment, stream, settings, vad_probs, prev_end_ms=None, next_start_ms=None):
    original = v2.evidence(segment, stream, settings, vad_probs, prev_end_ms)
    result = dict(original)
    flags = [f for f in original['flags'] if f not in ('short_utterance_review', 'low_vad_noise', 'uncertain_attribution')]
    opts = {**DEFAULTS, **settings.get('join_v3', {})}
    bopts = {**v2.V2_DEFAULTS, **settings.get('join_v2', {})}
    frames, durations, probs = frame_data(segment, stream, vad_probs)
    abuts_prev = prev_end_ms is not None and segment['start_ms'] - prev_end_ms <= opts['abut_ms']
    abuts_next = next_start_ms is not None and next_start_ms - segment['end_ms'] <= opts['abut_ms']
    handover = bool(frames and abuts_prev and len(frames) >= opts['handover_min_frames'] and
                    probs[0] >= opts['handover_probability'] and
                    sum(probs[len(probs) // 2:]) / len(probs[len(probs) // 2:]) < opts['handover_tail_probability'])
    if handover:
        taper = v2.boundary_taper(len(frames))
        for k in range(min(opts['handover_frames'], len(taper))):
            taper[k] *= opts['handover_factor']
        weights = [d * max(0., p - bopts['speech_floor']) ** bopts['weight_power'] * t
                   for d, p, t in zip(durations, probs, taper)]
        denominator = sum(weights)
        fallback = denominator < bopts['weight_epsilon']
        if fallback:
            weights, denominator = durations, sum(durations)
        own = [stream['scores'][i] >= stream['threshold'] for i in frames]
        result.update(owner_share=sum(w * label for w, label in zip(weights, own)) / denominator,
                      mean_margin=sum(w * (stream['scores'][i] - stream['threshold']) for w, i in zip(weights, frames)) / denominator,
                      weight_sum=denominator, weight_fallback=fallback)
    share = result['owner_share']
    if segment['audibility'] == 'noise':
        label = 'noise'
    elif result['coverage'] < settings['min_coverage'] or share is None:
        label = 'uncertain'
    elif frames and max(probs) < bopts['noise_max']:
        label = 'uncertain'
        flags.append('low_vad_uncertain')
    else:
        label = 'owner' if share >= settings['owner_share'] else 'other' if share <= settings['other_share'] else 'uncertain'
    if 'overlapping_segment_timestamp' in flags:
        label = 'uncertain'
    if label == 'uncertain':
        flags.append('uncertain_attribution')
    voiced_ms = result['voiced_frame_duration_ms'] or 0
    total_ms = sum(s['end_ms'] - s['start_ms'] for s in segment['source_spans'])
    if (label == 'other' and voiced_ms < bopts['short_ms']) or (label == 'owner' and
            (voiced_ms < opts['owner_short_ms'] or (total_ms <= opts['sandwich_ms'] and (abuts_prev or abuts_next)))):
        flags.append('short_utterance_review')
    if merged_islands(frames, probs, opts):
        flags.append('multi_utterance_merged_turn')
    result.update(owner_label=label, flags=list(dict.fromkeys(flags)), join_version='vad-weighted-v3-experimental',
                  v2_owner_share=original['owner_share'], handover_debleed_applied=handover,
                  abuts_previous=abuts_prev, abuts_next=abuts_next)
    return result


def run(import_path, transcript_path, detector_path, speech_path):
    imported, transcript, detector, speech = [read(p) for p in (import_path, transcript_path, detector_path, speech_path)]
    rec = imported['data']
    if any(obj['data']['recording_id'] != rec['recording_id'] for obj in (transcript, detector, speech)):
        raise ValueError('V3 artifact recording mismatch')
    if speech['data']['window_ms'] != 32 or abs(speech['data']['duration_ms'] - rec['duration_ms']) > .01:
        raise ValueError('V3 needs matching source-time 32 ms probabilities')
    if len(speech['data']['probabilities']) * 32 < rec['duration_ms']:
        raise ValueError('Incomplete VAD probabilities')
    settings = {k: get(k.upper(), default, float) for k, default in [('owner_share', .65), ('other_share', .35), ('min_coverage', .9)]}
    settings['join_v2'] = {k: get('JOIN_' + k.upper(), value, int if isinstance(value, int) else float) for k, value in v2.V2_DEFAULTS.items()}
    settings['join_v3'] = {k: get('JOIN3_' + k.upper(), value, int if isinstance(value, int) else float) for k, value in DEFAULTS.items()}

    def build():
        ordered = sorted(transcript['data']['segments'], key=lambda s: s['start_ms'])
        context, end = {}, None
        for idx, s in enumerate(ordered):
            context[s['id']] = (end, ordered[idx + 1]['start_ms'] if idx + 1 < len(ordered) else None)
            end = max(end or 0, s['end_ms'])
        output = []
        for s in transcript['data']['segments']:
            ev = evidence(s, detector['data'], settings, speech['data']['probabilities'], *context[s['id']])
            if rec['telemetry']['status'] != 'validated':
                ev['flags'].append('capture_health_unverified')
            ev['status'] = 'needs_review' if ev['flags'] else 'accepted'
            output.append({**s, **ev, 'spatial_wearer_label': ev['owner_label'], 'decided_by': detector['data']['candidate']})
        return {**transcript['data'], 'candidate': detector['data']['candidate'], 'segments': output,
                'join_version': 'vad-weighted-v3-experimental', 'speech_artifact': speech['id'],
                'detector_artifact': detector['id'], 'automatic_winner': None}

    return stage('attribution_v3.join', {'import': imported['id'], 'transcript': transcript['id'],
        'detector': detector['id'], 'speech': speech['id'], 'settings': settings,
        'v2_code': sha_file(v2.__file__)}, build)
