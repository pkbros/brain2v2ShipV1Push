"""Derived memories/actions: deterministic trust, separate A/B, audited lifecycle.

Accepted means attributed evidence passed this gate, not independently verified
semantic truth. Reads always recheck evidence so corrections cannot leave stale
accepted tasks. No writes/paid calls from MCP.
"""
import json
import re
import time
from . import store, signals
from .artifacts import digest, encoded, read

TABLES = ('memories', 'important_now')


def connect():
    db = store.connect()
    for table in TABLES:
        db.execute(f'''CREATE TABLE IF NOT EXISTS {table}(
            id TEXT PRIMARY KEY, candidate TEXT NOT NULL, session_id TEXT NOT NULL,
            kind TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL,
            lifecycle TEXT NOT NULL, data TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS item_event(id INTEGER PRIMARY KEY,
        item_id TEXT NOT NULL, lifecycle TEXT NOT NULL, at_ms INTEGER NOT NULL)''')
    db.commit()
    return db


def current_evidence(db, data):
    rows, reasons = [], []
    for e in data['item']['evidence']:
        r = db.execute('SELECT * FROM segment WHERE id=? AND candidate=?',
                       (e['segment_id'], data['source']['candidate'])).fetchone()
        if r is None:
            reasons.append('missing_evidence_turn')
            continue
        s = store.hit(db, r)
        rows.append(s)
        if r['session_id'] != data['source']['session_id'] or r['recording_id'] != data['source']['recording_id']:
            reasons.append('provenance_mismatch')
        snap = e['snapshot']
        if any(s.get(k) != snap.get(k) for k in ('text', 'owner_label', 'status', 'audibility', 'source_spans')):
            reasons.append('stale_evidence_reextract_required')
        if s['status'] != 'accepted' or s['owner_label'] not in ('owner', 'other') or s['audibility'] == 'noise':
            reasons.append('untrusted_evidence_turn')
        if e['quote'] not in s['text']:
            reasons.append('quote_no_longer_supported')
    kind, subject = data['item']['kind'], data['item']['subject']
    labels = {s['owner_label'] for s in rows}
    if kind == 'followup':
        if 'other' not in labels:
            reasons.append('followup_requires_other_speaker_promise')
    elif subject in ('owner', 'other') and subject not in labels and not (kind == 'semantic' and subject == 'owner'):
        reasons.append('subject_not_supported_by_speaker')
    return rows, sorted(set(reasons))


def materialize(db, row):
    data = json.loads(row['data'])
    sources, reasons = current_evidence(db, data)
    return {'id': row['id'], 'candidate': row['candidate'], 'session_id': row['session_id'],
            'recording_id': data['source']['recording_id'], 'kind': row['kind'], 'content': row['content'],
            'subject': data['item']['subject'], 'status': 'needs_review' if reasons else row['status'],
            'lifecycle': row['lifecycle'], 'trust_reasons': reasons,
            'date_text': data['item'].get('date_text'), 'due_date': data['item'].get('due_date'),
            'evidence': [{k: e[k] for k in ('segment_id', 'quote', 'source_spans')} for e in data['item']['evidence']],
            'policy': 'Attributed claim/proposed action, not independently verified truth. Candidate views are separate.'}


def index(artifact):
    obj = read(artifact)
    if obj.get('stage') != 'signals.extract':
        raise ValueError('Expected signals.extract artifact')
    data = obj['data']
    # Revalidate shape/quotes against recorded snapshot even if a file was supplied.
    cleaned = [{k: v for k, v in i.items() if k != 'evidence'} | {'evidence': [
        {k: e[k] for k in ('segment_id', 'quote')} for e in i['evidence']]} for i in data['items']]
    items = signals.validate({'items': cleaned}, data['source'])
    db = connect()
    ids = []
    try:
        db.execute('BEGIN IMMEDIATE')
        with db:
            for item in items:
                table = 'memories' if item['kind'] in signals.MEMORY_KINDS else 'important_now'
                item_id = digest([data['source']['candidate'], data['source']['session_id'], item['kind'],
                                  item['subject'], item['content'], [(e['segment_id'], e['quote']) for e in item['evidence']]])[:32]
                payload = {'source': {k: data['source'][k] for k in ('candidate', 'session_id', 'recording_id')},
                           'item': item, 'extraction': data['extraction'], 'artifact': str(artifact), 'artifact_id': obj['id']}
                _, reasons = current_evidence(db, payload)
                status = 'needs_review' if reasons else 'accepted'
                # New extraction refreshes evidence but never resets a user's done/dismissed lifecycle.
                db.execute(f'''INSERT INTO {table} VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status,data=excluded.data
                    WHERE {table}.status != excluded.status OR {table}.data != excluded.data''', (item_id, data['source']['candidate'],
                    data['source']['session_id'], item['kind'], item['content'], status, 'pending', encoded(payload).decode()))
                ids.append(item_id)
        return {'item_ids': sorted(set(ids)), 'count': len(set(ids))}
    finally:
        db.close()


def statistics():
    db = connect()
    try:
        db.execute('BEGIN')
        result = {}
        for table in TABLES:
            rows = [materialize(db, r) for r in db.execute(f'SELECT * FROM {table}')]
            result[table] = {'total': len(rows), 'accepted': sum(r['status'] == 'accepted' for r in rows),
                             'needs_review': sum(r['status'] == 'needs_review' for r in rows),
                             'open_accepted': sum(r['status'] == 'accepted' and r['lifecycle'] == 'pending' for r in rows)}
        return result
    finally:
        db.close()


def list_open_tasks(candidate='both', include_review=False, due_before=None, limit=20, offset=0):
    if due_before is not None:
        import datetime
        if datetime.date.fromisoformat(due_before).isoformat() != due_before:
            raise ValueError('due_before requires YYYY-MM-DD')
    return _query_items('important_now', candidate, include_review, limit, offset, due_before=due_before)


def search_memories(query='', candidate='both', include_review=False, kind=None, limit=20, offset=0):
    if query is None:
        query = ''
    if kind is not None and kind not in signals.MEMORY_KINDS:
        raise ValueError('Unknown memory kind')
    return _query_items('memories', candidate, include_review, limit, offset, text=query, kind=kind)


def _query_items(table, candidate, include_review, limit, offset, text=None, due_before=None, kind=None):
    from .mcp_server import CANDIDATES
    if candidate not in CANDIDATES:
        raise ValueError('Unknown candidate')
    if kind is not None and kind not in signals.MEMORY_KINDS:
        raise ValueError('Unknown memory kind')
    # An empty/whitespace query lists the most recent items (rowid DESC)
    # with no keyword-token requirement; a non-empty query keeps the
    # exact-token AND filter on the session-ordered view.
    recent_first = text is not None and not text.strip()
    terms = re.findall(r'\w+', text.casefold()) if (text is not None and text.strip()) else None
    order = 'rowid DESC' if recent_first else 'session_id,id'
    db = connect()
    try:
        db.execute('BEGIN')
        rows = db.execute(f"SELECT * FROM {table} WHERE (?='both' OR candidate=?) ORDER BY {order}",
                          (candidate, candidate)).fetchall()
        items = []
        for row in rows:
            item = materialize(db, row)
            if table == 'important_now' and item['lifecycle'] != 'pending':
                continue
            if not include_review and item['status'] != 'accepted':
                continue
            if kind is not None and item['kind'] != kind:
                continue
            if terms is not None and not all(t in re.findall(r'\w+', item['content'].casefold()) for t in terms):
                continue
            if due_before is not None and (item['due_date'] is None or item['due_date'] > due_before):
                continue
            items.append(item)
        selected, paging = store.page(items, limit, offset)
        return {'items': selected, **paging,
                'sort': 'rowid descending (most recent first)' if recent_first else 'session_id, item_id ascending',
                'policy': 'Review items excluded unless requested; undated items excluded by due_before. Unknown relative dates are not resolved.'}
    finally:
        db.close()


def get_item_provenance(item_id):
    db = connect()
    try:
        db.execute('BEGIN')
        for table in TABLES:
            row = db.execute(f'SELECT * FROM {table} WHERE id=?', (item_id,)).fetchone()
            if row:
                data = json.loads(row['data'])
                sources, _ = current_evidence(db, data)
                return {**materialize(db, row), 'source_turns': sources, 'extraction': data['extraction'],
                        'artifact': data['artifact'], 'artifact_id': data['artifact_id'],
                        'lifecycle_events': [dict(r) for r in db.execute('SELECT lifecycle,at_ms FROM item_event WHERE item_id=? ORDER BY id', (item_id,))]}
        raise ValueError('Unknown item_id; use list_open_tasks or search_memories')
    finally:
        db.close()


def transition(item_id, state):
    if state not in ('done', 'superseded', 'dismissed'):
        raise ValueError('Lifecycle transition must be pending -> done/superseded/dismissed')
    db = connect()
    outcome = None
    try:
        with db:
            row = db.execute('SELECT * FROM important_now WHERE id=?', (item_id,)).fetchone()
            if not row:
                raise ValueError('Unknown important-now item')
            if row['lifecycle'] == state:
                outcome = {'id': item_id, 'lifecycle': state}
            elif row['lifecycle'] != 'pending':
                raise ValueError('Terminal lifecycle state cannot be overwritten')
            else:
                db.execute('UPDATE important_now SET lifecycle=? WHERE id=?', (state, item_id))
                db.execute('INSERT INTO item_event(item_id,lifecycle,at_ms) VALUES(?,?,?)',
                           (item_id, state, time.time_ns() // 1000000))
                outcome = {'id': item_id, 'lifecycle': state}
    finally:
        db.close()
    from .cloud_sync import push_to_persist
    push_to_persist()
    return outcome
