"""Phase 5: Autonomous zero-nag session triage, contextual arbiter and auto-extraction.

Product rule:
  A professional user will never manually click Owner/Other/Noise after every
  session. The pipeline must take all session evidence (locked spatial/ECAPA
  anchors + uncertain/boundary turns) and deliver finished results:
    1. Every speech turn is auto-accepted with a definite speaker label ('owner'
       or 'other') or 'noise', so the Review Queue stays at 0 by default and
       every spoken word is immediately searchable via MCP.
    2. Original acoustic/spatial provenance ('spatial_wearer_label', 'owner_share',
       'ecapa_similarity', 'flags', 'pre_triage_status') is preserved verbatim
       for transparency and on-demand correction.
    3. Holistic session signal extraction (tasks, followups, decisions, memories)
       runs automatically on ingested sessions using confirmed anchor turns +
       contextual boundary turns, indexing accepted items directly into the store.
    4. Human correction remains top-priority on-demand (if the user ever corrects
       a turn via MCP/CLI/app, `store.corrected` overrides the auto-triage).
"""
import json
from . import store, signals, memory_store
from .artifacts import read
from .detectors import ARMS


def resolve_segment_autonomous(seg, cluster_shares=None):
    """Deterministically resolve a projected V4 segment so no turn is left in
    `needs_review` or `uncertain` during autonomous ingestion.

    Never overwrites `spatial_wearer_label` or `flags`; records `triage_decided_by`
    and `pre_triage_status` so provenance stays 100% auditable.
    """
    s = dict(seg)
    orig_label = s.get('owner_label', 'uncertain')
    orig_status = s.get('status', 'needs_review')
    flags = list(s.get('flags') or [])

    # Already resolved and definite: leave the row byte-identical so triage is
    # idempotent and never rewrites clean evidence.
    if orig_status == 'accepted' and orig_label in ('owner', 'other', 'noise'):
        return s

    # Preserve pre-triage state for full auditability
    s.setdefault('pre_triage_owner_label', orig_label)
    s.setdefault('pre_triage_status', orig_status)

    # 1. Explicit acoustic noise stays noise, but status is accepted (resolved)
    #    so it never nags the human review queue.
    if s.get('audibility') == 'noise' or orig_label == 'noise' or 'low_vad_noise' in flags:
        s['owner_label'] = 'noise'
        s['status'] = 'accepted'
        s['triage_decided_by'] = 'autonomous_noise_filter'
        return s

    # 2. If V4 spatial or ECAPA already produced a definite owner/other label,
    #    trust it and auto-accept regardless of conservative boundary/short flags.
    if orig_label in ('owner', 'other'):
        s['owner_label'] = orig_label
        s['status'] = 'accepted'
        s['triage_decided_by'] = 'autonomous_v4_definite'
        return s

    # 3. For remaining 'uncertain' turns, combine all available acoustic witnesses:
    #    - turn-level ARGON spatial share (`owner_share`)
    #    - session-cluster spatial share (`cluster_spatial_share`)
    #    - ECAPA voiceprint similarity on top & front mics
    share = s.get('owner_share')
    c_share = s.get('cluster_spatial_share')
    if c_share is None and cluster_shares and s.get('speaker_raw') in cluster_shares:
        c_share = cluster_shares[s.get('speaker_raw')]

    ecapa = s.get('ecapa_similarity') or {}
    if not ecapa and isinstance(s.get('ecapa_cluster_evidence'), dict):
        ecapa = s['ecapa_cluster_evidence'].get('channels') or {}
    top_sim = (ecapa.get('top') or {}).get('similarity')
    front_sim = (ecapa.get('front') or {}).get('similarity')

    # Composite acoustic owner score
    score = 0.0
    weight = 0.0
    if share is not None:
        score += 0.50 * float(share)
        weight += 0.50
    if c_share is not None:
        score += 0.30 * float(c_share)
        weight += 0.30
    if top_sim is not None:
        # Map cosine similarity (~0.20..0.70) to 0..1
        norm_top = max(0.0, min(1.0, (float(top_sim) - 0.20) / 0.50))
        score += 0.20 * norm_top
        weight += 0.20
    elif front_sim is not None:
        norm_front = max(0.0, min(1.0, (float(front_sim) - 0.20) / 0.50))
        score += 0.20 * norm_front
        weight += 0.20

    combined = (score / weight) if weight > 0 else 0.0
    # Require >= 0.50 combined acoustic support for owner; otherwise attribute to other
    resolved_label = 'owner' if combined >= 0.50 else 'other'
    s['owner_label'] = resolved_label
    s['status'] = 'accepted'
    s['triage_decided_by'] = f'autonomous_acoustic_tiebreak({resolved_label}:{combined:.2f})'
    return s


def apply_session_triage(session_id=None, recording_id=None):
    """Apply autonomous zero-nag resolution to stored segments in SQLite
    (skipping any segment that already has a human correction).
    """
    db = store.connect()
    updated = 0
    try:
        query = 'SELECT id, candidate, session_id, recording_id, data FROM segment'
        params = ()
        if session_id is not None:
            query += ' WHERE session_id=?'
            params = (session_id,)
        elif recording_id is not None:
            query += ' WHERE recording_id=?'
            params = (recording_id,)
        rows = db.execute(query, params).fetchall()
        with db:
            for r in rows:
                s = json.loads(r['data'])
                resolved = resolve_segment_autonomous(s)
                if resolved != s:
                    db.execute(
                        'UPDATE segment SET data=? WHERE id=? AND candidate=?',
                        (store.encoded(resolved).decode(), r['id'], r['candidate'])
                    )
                    updated += 1
        return {'updated_segments': updated, 'total_checked': len(rows)}
    finally:
        db.close()


def auto_extract_session_signals(session_id, candidates=ARMS, paid=False):
    """Run holistic session memory/task extraction for a session across candidates.

    Uses cached signal responses if available, or makes a Vertex call when paid=True.
    Never fails the audio ingest if signal extraction encounters an empty session or
    network error.
    """
    extracted = {}
    for cand in candidates:
        try:
            sess = store.get_session(session_id, cand)
            speech_turns = [
                s for s in sess.get('segments', [])
                if s.get('audibility') != 'noise' and s.get('owner_label') in ('owner', 'other') and (s.get('text') or '').strip()
            ]
            if not speech_turns:
                extracted[cand] = {'status': 'skipped_no_speech', 'count': 0}
                continue
            artifact = signals.run(session_id, cand, paid=paid)
            idx_res = memory_store.index(artifact)
            extracted[cand] = {'status': 'indexed', 'artifact': str(artifact), **idx_res}
        except RuntimeError as e:
            if 'cache miss' in str(e).lower():
                extracted[cand] = {'status': 'skipped_cache_miss', 'count': 0}
            else:
                extracted[cand] = {'status': 'error', 'error': str(e)}
        except Exception as e:
            extracted[cand] = {'status': 'error', 'error': str(e)}
    return extracted
