"""Find conversations BEFORE removing silence; exact, piecewise source maps."""
import math
from .artifacts import read, stage, digest
from .config import get


def separate(spans, recording_id, gap_ms=10000, cap_ms=480000):
    if gap_ms < 0 or cap_ms <= 0:
        raise ValueError('Invalid session gap/cap')
    groups = []
    for span in spans:
        start, end = round(span['start_ms']), round(span['end_ms'])
        if end <= start or start < 0:
            raise ValueError('Invalid speech span')
        if groups and start < groups[-1][-1]['end_ms']:
            raise ValueError('Speech spans must be sorted and nonoverlapping')
        if not groups or start - groups[-1][-1]['end_ms'] > gap_ms:
            groups.append([])
        groups[-1].append({**span, 'start_ms': start, 'end_ms': end})
    result = []
    for group in groups:
        group_id = digest([recording_id, group[0]['start_ms']])[:20]
        parts, current = [], []
        for span in group:
            start, end = span['start_ms'], span['end_ms']
            while start < end:
                if current and start - current[0]['start_ms'] >= cap_ms:
                    parts.append(current)
                    current = []
                limit = (current[0]['start_ms'] if current else start) + cap_ms
                stop = min(end, limit)
                current.append({**span, 'start_ms': start, 'end_ms': stop})
                start = stop
                if start < end:
                    parts.append(current)
                    current = []
        if current:
            parts.append(current)
        for part_idx, part in enumerate(parts):
            merged, maps = 0, []
            for span in part:
                length = span['end_ms'] - span['start_ms']
                maps.append({**span, 'merged_start_ms': merged, 'merged_end_ms': merged + length})
                merged += length
            result.append({'id': digest([recording_id, maps])[:20],
                           'context_group': group_id, 'part_index': part_idx, 'part_count': len(parts),
                           'start_ms': part[0]['start_ms'], 'end_ms': part[-1]['end_ms'],
                           'merged_duration_ms': merged, 'maps': maps})
    return result


def source_spans(session, start_ms, end_ms):
    if not all(math.isfinite(v) for v in (start_ms, end_ms)) or not (
            0 <= start_ms < end_ms <= session['merged_duration_ms']):
        raise ValueError('Transcript timestamp outside this session audio')
    out = []
    for m in session['maps']:
        lo, hi = max(start_ms, m['merged_start_ms']), min(end_ms, m['merged_end_ms'])
        if hi > lo:
            out.append({'start_ms': m['start_ms'] + lo - m['merged_start_ms'],
                        'end_ms': m['start_ms'] + hi - m['merged_start_ms']})
    if not out:
        raise ValueError('Transcript has no mapped audio')
    return out


def audio_bytes(source, session):
    import numpy as np
    from .audio import read_front, wav_bytes
    return wav_bytes(np.concatenate([read_front(source, m['start_ms'], m['end_ms'])
                                    for m in session['maps']]))


def run(speech_path):
    speech = read(speech_path)
    gap, cap = get('SESSION_GAP_MS', 10000, int), get('SESSION_CAP_MS', 480000, int)
    return stage('sessions.split', {'speech': speech['id'], 'gap_ms': gap, 'cap_ms': cap}, lambda: {
        'recording_id': speech['data']['recording_id'],
        'sessions': separate(speech['data']['spans'], speech['data']['recording_id'], gap, cap)})
