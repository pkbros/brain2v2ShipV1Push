"""Rebuildable SQLite/FTS projection; immutable evidence + durable correction overlay."""
import json
import re
import sqlite3
import time
import math
import wave
from pathlib import Path
from .artifacts import digest, encoded, read, sha_file
from .config import runtime


def connect():
    db = sqlite3.connect(runtime() / 'brain2.db', timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS recording(id TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS session(id TEXT PRIMARY KEY, recording_id TEXT NOT NULL, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS segment(id TEXT NOT NULL, candidate TEXT NOT NULL,
            session_id TEXT NOT NULL, recording_id TEXT NOT NULL, artifact TEXT NOT NULL,
            data TEXT NOT NULL, PRIMARY KEY(id,candidate));
        CREATE TABLE IF NOT EXISTS correction(id INTEGER PRIMARY KEY, segment_id TEXT NOT NULL,
            candidate TEXT NOT NULL, patch TEXT NOT NULL, at_ms INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS review(session_id TEXT PRIMARY KEY, verdict TEXT NOT NULL,
            note TEXT NOT NULL, at_ms INTEGER NOT NULL);
        CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
            segment_id UNINDEXED, candidate UNINDEXED, text, tokenize='unicode61');
    ''')
    return db


def corrected(db, value, candidate):
    s = dict(value)
    fields = set()
    for row in db.execute('SELECT patch FROM correction WHERE segment_id=? AND candidate IN (?,?) ORDER BY id',
                          (s['id'], candidate, '*')):
        patch = json.loads(row['patch'])
        fields.update(patch)
        s.update(patch)
    if fields:
        s['human_corrected_fields'] = sorted(fields)
        s['model_owner_label'] = value['owner_label']
        s['model_text'] = value['text']
        if 'owner_label' in fields:
            s['decided_by'] = 'human_correction'
    return s


def index(import_path, sessions_path, joined_paths):
    recording = read(import_path)['data']
    sessions = read(sessions_path)['data']['sessions']
    objects = [(path, read(path)) for path in joined_paths]
    session_ids = {s['id'] for s in sessions}
    if any(obj['data']['recording_id'] != recording['recording_id'] or
           obj['data']['session_id'] not in session_ids for _, obj in objects):
        raise ValueError('Index artifacts have mismatched recording/session provenance')
    db = connect()
    try:
        with db:
            db.execute('INSERT INTO recording VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',
                       (recording['recording_id'], encoded(recording).decode()))
            for s in sessions:
                db.execute('INSERT INTO session VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',
                           (s['id'], recording['recording_id'], encoded(s).decode()))
            # Retire stale projection rows after sessionization changes, but retain
            # all immutable artifacts/corrections. Other candidate views are untouched.
            for candidate in {obj['data']['candidate'] for _, obj in objects}:
                old_rows = db.execute('SELECT id,session_id FROM segment WHERE recording_id=? AND candidate=?',
                                      (recording['recording_id'], candidate)).fetchall()
                for row in old_rows:
                    if row['session_id'] not in session_ids:
                        db.execute('DELETE FROM search_index WHERE segment_id=? AND candidate=?', (row['id'], candidate))
                        db.execute('DELETE FROM segment WHERE id=? AND candidate=?', (row['id'], candidate))
            for path, obj in objects:
                data, candidate = obj['data'], obj['data']['candidate']
                # This candidate/session's new revision replaces only its projection,
                # not artifacts or corrections. Prevent stale segments after re-segmentation.
                old = db.execute('SELECT id FROM segment WHERE session_id=? AND candidate=?',
                                 (data['session_id'], candidate)).fetchall()
                for row in old:
                    db.execute('DELETE FROM search_index WHERE segment_id=? AND candidate=?', (row['id'], candidate))
                db.execute('DELETE FROM segment WHERE session_id=? AND candidate=?', (data['session_id'], candidate))
                for s in data['segments']:
                    s = project(s)
                    db.execute('INSERT INTO segment VALUES(?,?,?,?,?,?)', (s['id'], candidate,
                        data['session_id'], data['recording_id'], str(Path(path).resolve()), encoded(s).decode()))
                    effective = corrected(db, s, candidate)
                    db.execute('INSERT INTO search_index(segment_id,candidate,text) VALUES(?,?,?)',
                               (s['id'], candidate, effective['text']))
            for old in db.execute('SELECT id FROM session WHERE recording_id=?', (recording['recording_id'],)).fetchall():
                if old['id'] not in session_ids and not db.execute(
                        'SELECT 1 FROM segment WHERE session_id=? LIMIT 1', (old['id'],)).fetchone():
                    db.execute('DELETE FROM session WHERE id=?', (old['id'],))
    finally:
        db.close()


def correction(segment_id, patch, candidate='*'):
    allowed = {'text', 'owner_label', 'status'}
    if not patch or set(patch) - allowed:
        raise ValueError('Correction accepts only text, owner_label and status')
    if 'owner_label' in patch and patch['owner_label'] not in ('owner', 'other', 'uncertain', 'overlap', 'noise'):
        raise ValueError('Invalid corrected label')
    if 'status' in patch and patch['status'] not in ('accepted', 'needs_review', 'rejected'):
        raise ValueError('Invalid corrected status')
    if 'text' in patch and not isinstance(patch['text'], str):
        raise ValueError('Text must be a string')
    db = connect()
    try:
        rows = db.execute('SELECT * FROM segment WHERE id=?', (segment_id,)).fetchall()
        rows = [r for r in rows if candidate == '*' or r['candidate'] == candidate]
        if not rows:
            raise ValueError('Segment/candidate not found')
        with db:
            db.execute('INSERT INTO correction(segment_id,candidate,patch,at_ms) VALUES(?,?,?,?)',
                       (segment_id, candidate, encoded(patch).decode(), time.time_ns() // 1000000))
            for r in rows:
                s = corrected(db, json.loads(r['data']), r['candidate'])
                db.execute('DELETE FROM search_index WHERE segment_id=? AND candidate=?', (segment_id, r['candidate']))
                db.execute('INSERT INTO search_index VALUES(?,?,?)', (segment_id, r['candidate'], s['text']))
    finally:
        db.close()
    from .cloud_sync import push_to_persist
    push_to_persist()


def manual_comparison(session_id, verdict, note=''):
    from .argon import ARMS
    if verdict not in (*ARMS, 'tie', 'neither', 'not_evaluated'):
        raise ValueError('Manual verdict must name a candidate, tie, neither or not_evaluated')
    db = connect()
    try:
        if not db.execute('SELECT 1 FROM session WHERE id=?', (session_id,)).fetchone():
            raise ValueError('Unknown session')
        with db:
            db.execute('INSERT INTO review VALUES(?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET '
                       'verdict=excluded.verdict,note=excluded.note,at_ms=excluded.at_ms',
                       (session_id, verdict, note, time.time_ns() // 1000000))
    finally:
        db.close()


def hit(db, r, rec_cache=None):
    s = corrected(db, json.loads(r['data']), r['candidate'])
    rec_info = {}
    if rec_cache is not None:
        rec = rec_cache.get(r['recording_id'])
        if rec is None:
            rec_row = db.execute('SELECT data FROM recording WHERE id=?', (r['recording_id'],)).fetchone()
            rec = json.loads(rec_row[0]) if rec_row else {}
            rec_cache[r['recording_id']] = rec
        wall_ms = rec.get('wall_start_ms')
        rec_info = {
            'wall_start_ms': wall_ms,
            'recorded_at_utc': iso_utc(wall_ms),
            'turn_wall_start_utc': iso_utc(wall_ms + s['start_ms']) if wall_ms is not None and 'start_ms' in s else None,
            'time_source': rec.get('time_source', 'unknown')
        }
    return {**s, **rec_info, 'candidate': r['candidate'], 'session_id': r['session_id'],
            'recording_id': r['recording_id'], 'citation': {'recording_id': r['recording_id'],
            'session_id': r['session_id'], 'source_spans': s['source_spans']}}


def iso_utc(epoch_ms):
    if epoch_ms is None:
        return None
    import datetime
    return datetime.datetime.fromtimestamp(epoch_ms / 1000.0, tz=datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


COMPACT_TURN_KEYS = (
    'id', 'candidate', 'session_id', 'recording_id', 'start_ms', 'end_ms',
    'source_spans', 'text', 'audibility', 'owner_label', 'status',
    'spatial_wearer_label', 'fused_decided_by', 'flags', 'owner_share',
    'human_corrected_fields', 'model_owner_label', 'model_text', 'decided_by',
    'pipeline_version', 'rank', 'wall_start_ms', 'recorded_at_utc',
    'turn_wall_start_utc', 'time_source', 'citation', 'segment_id',
    'correction_commands', 'approve_command'
)


def compact_segment(s):
    out = {k: s[k] for k in COMPACT_TURN_KEYS if k in s and s[k] is not None}
    if s.get('ecapa_cluster_evidence'):
        ch = s['ecapa_cluster_evidence'].get('channels', {})
        out['ecapa_similarity'] = {
            k: {'similarity': v.get('similarity'), 'voiced_s': v.get('voiced_s')}
            for k, v in ch.items() if isinstance(v, dict)
        }
    return out


def project(segment):
    """Resolve only the live projection; never rewrite immutable spatial evidence."""
    s = dict(segment)
    if 'fused_owner_label' in s:
        s.update(spatial_wearer_label=s.get('spatial_wearer_label', s['owner_label']),
                 owner_label=s['fused_owner_label'], status=s['fused_status'],
                 flags=s['fused_flags'], fused_decided_by=s['resolved_by'],
                 pipeline_version='v2-blended-joint-cluster')
    return s


def review_queue(candidate='both'):
    db = connect()
    try:
        rows = db.execute("SELECT * FROM segment WHERE (?='both' OR candidate=?) ORDER BY recording_id,session_id,id,candidate",
                          (candidate, candidate)).fetchall()
        output = []
        for r in rows:
            s = hit(db, r)
            if s['status'] != 'needs_review':
                continue
            commands = {label: f"main.py correct {s['id']} --label {label} --status accepted"
                        for label in ('owner', 'other', 'uncertain', 'noise')}
            output.append({**s, 'segment_id': s['id'], 'correction_commands': commands,
                           'approve_command': f"main.py correct {s['id']} --status accepted"})
        return {'segments': output, 'count': len(output)}
    finally:
        db.close()


def page(items, limit, offset, maximum=100):
    if type(limit) is not int or not 1 <= limit <= maximum or type(offset) is not int or offset < 0:
        raise ValueError(f'limit must be 1..{maximum}; offset must be a nonnegative integer')
    total = len(items)
    selected = items[offset:offset + limit]
    next_offset = offset + len(selected) if offset + len(selected) < total else None
    return selected, {'total': total, 'limit': limit, 'offset': offset,
                      'next_offset': next_offset, 'has_more': next_offset is not None}


def time_bounds(from_ms, to_ms):
    for v in (from_ms, to_ms):
        if v is not None and (type(v) not in (int, float) or not math.isfinite(v) or v < 0):
            raise ValueError('Source-time bounds must be finite nonnegative milliseconds')
    if from_ms is not None and to_ms is not None and from_ms >= to_ms:
        raise ValueError('from_ms must be less than to_ms (half-open interval)')


GROUP_CANDIDATE_KEYS = (
    'candidate', 'text', 'owner_label', 'status', 'spatial_wearer_label',
    'fused_decided_by', 'flags', 'owner_share', 'human_corrected_fields',
    'model_owner_label', 'model_text', 'decided_by', 'pipeline_version',
    'rank', 'ecapa_similarity', 'correction_commands', 'approve_command'
)


def group_turns(rows, verbose=False):
    groups = {}
    for s in rows:
        key = (s['recording_id'], s['session_id'], s['id'])
        if key not in groups:
            groups[key] = {
                'turn_id': s['id'],
                'recording_id': s['recording_id'],
                'session_id': s['session_id'],
                'start_ms': s.get('start_ms'),
                'end_ms': s.get('end_ms'),
                'source_spans': s['source_spans'],
                'text': s.get('text'),
                'audibility': s.get('audibility'),
                'wall_start_ms': s.get('wall_start_ms'),
                'recorded_at_utc': s.get('recorded_at_utc'),
                'turn_wall_start_utc': s.get('turn_wall_start_utc'),
                'time_source': s.get('time_source'),
                'candidates': []
            }
        cand_view = s if verbose else {k: s[k] for k in GROUP_CANDIDATE_KEYS if k in s and s[k] is not None}
        groups[key]['candidates'].append(cand_view)
    return list(groups.values())


SEARCH_POLICY = 'Keyword match is NOT proof of an answer. Read context and cite exact supporting spans.'


def search(query, candidate='both', include_review=False, limit=10, offset=0,
           recording_id=None, session_id=None, owner_label=None, status=None,
           from_ms=None, to_ms=None, grouped=False, verbose=False):
    time_bounds(from_ms, to_ms)
    if (from_ms is not None or to_ms is not None) and not (recording_id or session_id):
        raise ValueError('Source-time filters require recording_id or session_id; these are not wall-clock dates')
    terms = re.findall(r'\w+', query, flags=re.UNICODE)[:20]
    if not terms:
        _, paging = page([], limit, offset, 50)
        return {'hits': [], 'reason': 'No searchable terms', 'evidence_found': False,
                'policy': SEARCH_POLICY, 'search_mode': 'exact_tokens_and', 'grouped': grouped,
                'sort': 'bm25 ascending, recording_id, session_id, start_ms, turn_id, candidate', **paging}
    # Escape FTS syntax; user text never becomes SQL or an unrestricted MATCH expression.
    match = ' AND '.join('"' + t.replace('"', '""') + '"' for t in terms)
    db = connect()
    try:
        rows = db.execute('''SELECT s.*, bm25(search_index) AS rank FROM search_index
            JOIN segment s ON s.id=search_index.segment_id AND s.candidate=search_index.candidate
            WHERE search_index MATCH ? AND (?='both' OR s.candidate=?) ORDER BY rank,s.recording_id,s.session_id,s.id,s.candidate''',
            (match, candidate, candidate)).fetchall()
        hits = []
        rec_cache = {}
        for r in rows:
            s = hit(db, r, rec_cache=rec_cache)
            if s['status'] == 'rejected' or (not include_review and s['status'] != 'accepted'):
                continue
            if s['audibility'] == 'noise':
                continue
            if any(value is not None and s[field] != value for field, value in (
                    ('recording_id', recording_id), ('session_id', session_id), ('owner_label', owner_label), ('status', status))):
                continue
            if not any((to_ms is None or p['start_ms'] < to_ms) and
                       (from_ms is None or p['end_ms'] > from_ms) for p in s['source_spans']):
                continue
            s['rank'] = r['rank']
            hits.append(s if verbose else compact_segment(s))
        hits.sort(key=lambda s: (s['rank'], s['recording_id'], s['session_id'], s['start_ms'], s['id'], s['candidate']))
        if grouped:
            hits = group_turns(hits, verbose=verbose)
        selected, paging = page(hits, limit, offset, 50)
        return {'hits': selected, 'evidence_found': bool(hits),
                'reason': None if hits else 'No matching approved record; try include_review for unresolved evidence',
                'policy': SEARCH_POLICY, 'search_mode': 'exact_tokens_and', 'grouped': grouped,
                'sort': 'bm25 ascending, recording_id, session_id, start_ms, turn_id, candidate', **paging}
    finally:
        db.close()


def get_session(session_id, candidate='both', grouped=False, verbose=False):
    db = connect()
    try:
        row = db.execute('SELECT * FROM session WHERE id=?', (session_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown session_id; use list_sessions to obtain a session id (not recording or segment id)')
        rec_row = db.execute('SELECT data FROM recording WHERE id=?', (row['recording_id'],)).fetchone()
        rec = json.loads(rec_row[0]) if rec_row else {}
        rec_cache = {row['recording_id']: rec}
        rows = db.execute("SELECT * FROM segment WHERE session_id=? AND (?='both' OR candidate=?)",
                          (session_id, candidate, candidate)).fetchall()
        raw_segments = [hit(db, r, rec_cache=rec_cache) for r in rows]
        raw_segments.sort(key=lambda s: (s['start_ms'], s['id'], s['candidate']) if grouped else (s['candidate'], s['start_ms'], s['id']))
        segments = raw_segments if verbose else [compact_segment(s) for s in raw_segments]
        verdict = db.execute('SELECT verdict,note FROM review WHERE session_id=?', (session_id,)).fetchone()
        by_segment = {}
        for s in raw_segments:
            by_segment.setdefault(s['id'], {})[s['candidate']] = s['owner_label']
        disagreements = [{'segment_id': key, 'labels': labels} for key, labels in by_segment.items()
                         if len(set(labels.values())) > 1]
        sess_data = json.loads(row['data'])
        if not verbose and 'maps' in sess_data:
            sess_data = {k: v for k, v in sess_data.items() if k != 'maps'}
        wall_ms = rec.get('wall_start_ms')
        sess_wall_utc = iso_utc(wall_ms + sess_data.get('start_ms', 0)) if wall_ms is not None else None
        return {**sess_data, 'recording_id': row['recording_id'],
                'wall_start_ms': wall_ms, 'recorded_at_utc': iso_utc(wall_ms),
                'session_wall_start_utc': sess_wall_utc, 'time_source': rec.get('time_source', 'unknown'),
                'segments': group_turns(segments, verbose=verbose) if grouped else segments, 'grouped': grouped,
                'total_candidate_rows': len(segments), 'total_turns': len(by_segment),
                'candidate_disagreements': disagreements,
                'manual_comparison': dict(verdict) if verdict else {'verdict': 'not_evaluated'},
                'policy': 'Unresolved evidence is visible for review, not confirmed owner memory.'}
    finally:
        db.close()


def list_sessions(limit=20, offset=0, recording_id=None, verbose=False):
    db = connect()
    try:
        result = []
        rows = db.execute('SELECT * FROM session WHERE (? IS NULL OR recording_id=?) ORDER BY recording_id,id',
                          (recording_id, recording_id)).fetchall()
        rows, paging = page(rows, limit, offset)
        rec_cache = {}
        for row in rows:
            s = json.loads(row['data'])
            rec = rec_cache.get(row['recording_id'])
            if rec is None:
                rec_row = db.execute('SELECT data FROM recording WHERE id=?', (row['recording_id'],)).fetchone()
                rec = json.loads(rec_row[0]) if rec_row else {}
                rec_cache[row['recording_id']] = rec
            wall_ms = rec.get('wall_start_ms')
            item = {k: s[k] for k in ('id', 'context_group', 'part_index', 'part_count', 'start_ms', 'end_ms')}
            item['recording_id'] = row['recording_id']
            item['wall_start_ms'] = wall_ms
            item['recorded_at_utc'] = iso_utc(wall_ms)
            item['session_wall_start_utc'] = iso_utc(wall_ms + s.get('start_ms', 0)) if wall_ms is not None else None
            item['time_source'] = rec.get('time_source', 'unknown')
            summary = {}
            full_views = {}
            preview_lines = []
            for r in db.execute('SELECT * FROM segment WHERE session_id=? ORDER BY id', (row['id'],)):
                v = hit(db, r)
                cand = r['candidate']
                st = summary.setdefault(cand, {'turns': 0, 'accepted': 0, 'needs_review': 0, 'owner_turns': 0, 'other_turns': 0})
                st['turns'] += 1
                st['accepted'] += v['status'] == 'accepted'
                st['needs_review'] += v['status'] == 'needs_review'
                st['owner_turns'] += v['owner_label'] == 'owner'
                st['other_turns'] += v['owner_label'] == 'other'
                if len(preview_lines) < 3 and v.get('text') and v.get('audibility') != 'noise':
                    preview_lines.append(f"[{v['owner_label']}] {v['text'][:100]}")
                if verbose:
                    full_views.setdefault(cand, []).append({
                        k: v.get(k) for k in ('id', 'owner_label', 'status', 'spatial_wearer_label',
                            'fused_decided_by', 'flags', 'owner_share', 'source_spans', 'pipeline_version')})
            item['candidate_summary'] = summary
            item['preview'] = ' | '.join(preview_lines)
            if verbose:
                item['candidate_views'] = full_views
            result.append(item)
        return {'sessions': result, 'sort': 'recording_id, session_id ascending', **paging}
    finally:
        db.close()


def clip(segment_id, verbose=False):
    """Local source URI only: no huge audio blobs in model context."""
    db = connect()
    try:
        row = db.execute('SELECT * FROM segment WHERE id=? LIMIT 1', (segment_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown segment_id; use get_session or search_sessions to obtain a turn id')
        rec = json.loads(db.execute('SELECT data FROM recording WHERE id=?', (row['recording_id'],)).fetchone()[0])
        path = Path(rec['source'])
        s = json.loads(row['data'])
        wall_ms = rec.get('wall_start_ms')
        metadata = {'sample_rate': rec.get('sample_rate'), 'channels': rec.get('channels'),
                    'channel_count': len(rec['channels']) if rec.get('channels') else None,
                    'sample_width_bytes': 2 if rec.get('sample_rate') == 48000 else None,
                    'source_duration_ms': rec.get('duration_ms'),
                    'wall_start_ms': wall_ms, 'recorded_at_utc': iso_utc(wall_ms),
                    'time_source': rec.get('time_source', 'unknown'),
                    'source_sha256': rec.get('sha256'), 'checksum_verified': False,
                    'duration_ms': sum(p['end_ms'] - p['start_ms'] for p in s['source_spans'])}
        if path.exists():
            with wave.open(str(path), 'rb') as w:
                metadata.update(sample_rate=w.getframerate(), channel_count=w.getnchannels(),
                                sample_width_bytes=w.getsampwidth(), source_duration_ms=w.getnframes() * 1000 / w.getframerate())
        views = [hit(db, r) for r in db.execute('SELECT * FROM segment WHERE id=?', (segment_id,))]
        return {'recording_id': row['recording_id'], 'source_uri': path.as_uri(),
                'source_path': str(path),
                **metadata,
                'available': path.exists(), 'source_spans': s['source_spans'],
                'candidate_views': views if verbose else [compact_segment(v) for v in views],
                'note': 'Local original audio; spans are exact, gaps are not part of the quote.'}
    finally:
        db.close()


def list_review(candidate='both', recording_id=None, session_id=None, limit=20, offset=0, grouped=False, verbose=False):
    rows = [s if verbose else compact_segment(s) for s in review_queue(candidate)['segments']
            if (recording_id is None or s['recording_id'] == recording_id) and
               (session_id is None or s['session_id'] == session_id)]
    rows.sort(key=lambda s: (s['recording_id'], s['session_id'], s['start_ms'], s['id'], s['candidate']))
    if grouped:
        rows = group_turns(rows, verbose=verbose)
    rows, paging = page(rows, limit, offset)
    return {'segments': rows, 'grouped': grouped, 'sort': 'recording_id, session_id, start_ms, turn_id, candidate',
            'policy': 'Review evidence is unresolved, not confirmed owner memory. Corrections require explicit human action.', **paging}


def list_recordings(limit=20, offset=0):
    db = connect()
    try:
        rows = db.execute('SELECT * FROM recording ORDER BY id').fetchall()
        rows, paging = page(rows, limit, offset)
        output = []
        for row in rows:
            rec = json.loads(row['data'])
            candidates = {}
            for r in db.execute('SELECT * FROM segment WHERE recording_id=?', (row['id'],)):
                s = hit(db, r)
                c = candidates.setdefault(r['candidate'], {'segments': 0, 'needs_review': 0, 'pipeline_versions': set()})
                c['segments'] += 1
                c['needs_review'] += s['status'] == 'needs_review'
                c['pipeline_versions'].add(s.get('pipeline_version', 'legacy'))
            for c in candidates.values():
                c['pipeline_versions'] = sorted(c['pipeline_versions'])
            wall_ms = rec.get('wall_start_ms')
            output.append({'recording_id': row['id'], 'source_uri': Path(rec['source']).as_uri(),
                           'available': Path(rec['source']).exists(), 'duration_ms': rec.get('duration_ms'),
                           'wall_start_ms': wall_ms, 'recorded_at_utc': iso_utc(wall_ms),
                           'time_source': rec.get('time_source', 'unknown'),
                           'sha256': rec.get('sha256'), 'session_count': db.execute(
                               'SELECT COUNT(*) FROM session WHERE recording_id=?', (row['id'],)).fetchone()[0],
                           'candidates': candidates})
        return {'recordings': output, 'sort': 'recording_id ascending', **paging}
    finally:
        db.close()


def status():
    db = connect()
    try:
        counts = {name: db.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0]
                  for name in ('recording', 'session', 'segment', 'correction', 'review')}
        grouped = []
        for row in db.execute('SELECT * FROM segment'):
            s = corrected(db, json.loads(row['data']), row['candidate'])
            grouped.append((row['candidate'], s['status']))
    finally:
        db.close()
    from collections import Counter
    from .config import get
    calls = [read(p) for p in (runtime() / 'calls').glob('*.json')]
    inputs = sum((c.get('usage') or {}).get('prompt_token_count') or 0 for c in calls)
    outputs = sum((c.get('usage') or {}).get('candidates_token_count') or 0 for c in calls)
    thoughts = sum((c.get('usage') or {}).get('thoughts_token_count') or 0 for c in calls)
    in_rate, out_rate = get('INPUT_USD_PER_MILLION', ''), get('OUTPUT_USD_PER_MILLION', '')
    estimated = ((inputs * float(in_rate) + (outputs + thoughts) * float(out_rate)) / 1e6
                  if in_rate and out_rate else None)
    from . import memory_store
    signal_calls = [read(p) for p in (runtime() / 'signal_calls').glob('*.json')]
    return {'counts': counts, 'candidate_status': {f'{c}:{s}': n for (c, s), n in Counter(grouped).items()},
            'human_corrections': counts['correction'], 'manual_comparison_verdicts': counts['review'],
            'pending_review_candidate_rows': sum(s == 'needs_review' for _, s in grouped),
            'memory_stores': memory_store.statistics(), 'saved_signal_responses': len(signal_calls),
            'signal_usage': {'input_tokens': sum((c.get('usage') or {}).get('prompt_token_count') or 0 for c in signal_calls),
                            'output_tokens': sum((c.get('usage') or {}).get('candidates_token_count') or 0 for c in signal_calls),
                            'thinking_tokens': sum((c.get('usage') or {}).get('thoughts_token_count') or 0 for c in signal_calls)},
            'saved_paid_responses': len(calls), 'input_tokens': inputs, 'output_tokens': outputs,
            'thinking_tokens': thoughts, 'estimated_cost_usd': estimated,
            'cost_note': 'Estimate covers transcription only when rates supplied. Signal usage is reported separately; retries/interrupted calls may incur additional billing.'}
