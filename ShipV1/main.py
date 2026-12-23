"""ShipV1 CLI: standalone stages first; `run` is the optional orchestrator."""
import argparse
import json
import sys
from pathlib import Path

# Parent research/environment stays read-only, including bytecode caches.
sys.dont_write_bytecode = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('mcp', help='Local read-only stdio MCP; no cloud calls')
    p = sub.add_parser('serve', help='Local HTTP API server for companion app ingestion and review')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=8765)
    p = sub.add_parser('fit', help='Explicitly freeze/reproduce detector models from the eight reference captures')
    p.add_argument('capture_dir')
    p = sub.add_parser('import')
    p.add_argument('wav')
    p = sub.add_parser('vad')
    p.add_argument('import_artifact')
    p = sub.add_parser('sessions')
    p.add_argument('speech_artifact')
    p = sub.add_parser('detect')
    p.add_argument('import_artifact')
    p.add_argument('model_bundle')
    p.add_argument('candidate', choices=['A', 'B'])
    p = sub.add_parser('transcribe', help='PAID: one cached Vertex call per session')
    p.add_argument('import_artifact')
    p.add_argument('sessions_artifact')
    p = sub.add_parser('join')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('detector_artifact')
    p.add_argument('--speech', help='Cached speech.vad artifact; enables VAD-weighted v2 (no cloud calls)')
    p = sub.add_parser('join-v3', help='Experimental isolated V3 spatial adapter; cached inputs only')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('detector_artifact')
    p.add_argument('speech_artifact')
    p = sub.add_parser('voiceprint', help='Offline registered-voice evidence, front/top separate')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('speech_artifact')
    p.add_argument('gallery')
    p = sub.add_parser('fuse-voiceprint', help='Experimental account-identity hypothesis; does not replace spatial labels')
    p.add_argument('joined_artifact')
    p.add_argument('voiceprint_artifact')
    p = sub.add_parser('ecapa-enroll', help='Build/reuse local four-source ECAPA registration; no training/download')
    p = sub.add_parser('ecapa-evidence', help='Offline all-cluster ECAPA diagnostics; not locked-label resolution')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('speech_artifact')
    p.add_argument('gallery')
    p = sub.add_parser('ecapa-resolve', help='Resolve eligible turns only, using requested-cluster ECAPA evidence')
    p.add_argument('joined_artifact')
    p.add_argument('voiceprint_artifact')
    p = sub.add_parser('diff', help='Independent comparison sidecar; does not alter candidate outputs')
    p.add_argument('joined_a')
    p.add_argument('joined_b')
    p = sub.add_parser('index')
    p.add_argument('import_artifact')
    p.add_argument('sessions_artifact')
    p.add_argument('joined_artifacts', nargs='+')
    p = sub.add_parser('search')
    p.add_argument('query')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('session')
    p.add_argument('session_id')
    p = sub.add_parser('list')
    sub.add_parser('status', help='Store counts, saved API calls and token usage')
    p = sub.add_parser('correct', help='Human correction overlay (app later)')
    p.add_argument('segment_id')
    p.add_argument('patch_json', nargs='?')
    p.add_argument('--label', choices=['owner', 'other', 'uncertain', 'overlap', 'noise'])
    p.add_argument('--status', choices=['accepted', 'needs_review', 'rejected'])
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p = sub.add_parser('compare', help='Record YOUR manual pipeline verdict, never automatic')
    p.add_argument('session_id')
    p.add_argument('verdict', choices=['A', 'B', 'tie', 'neither', 'not_evaluated'])
    p.add_argument('--note', default='')
    p = sub.add_parser('ingest-dir', help='Ingest paired REC WAV/CSV files through V4; cache-only unless --paid')
    p.add_argument('folder')
    p.add_argument('bundle', nargs='?')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p.add_argument('--paid', action='store_true')
    p = sub.add_parser('review-queue', help='List unresolved segments and correction commands')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p = sub.add_parser('run', help='Full V4 pipeline; cache-only unless --paid')
    p.add_argument('wav')
    p.add_argument('model_bundle')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p.add_argument('--paid', action='store_true', help='Explicitly permit cached Vertex transcription')
    p = sub.add_parser('extract-signals', help='Semantic proposals from one session: supplied JSON or cached/explicit paid Vertex')
    p.add_argument('session_id')
    p.add_argument('proposals', nargs='?')
    p.add_argument('--candidate', choices=['A', 'B'], required=True)
    p.add_argument('--paid', action='store_true')
    p = sub.add_parser('index-signals', help='Validate/gate and index a signals.extract artifact')
    p.add_argument('artifact')
    p = sub.add_parser('item-state', help='Explicit human lifecycle update, never model-executed')
    p.add_argument('item_id')
    p.add_argument('state', choices=['done', 'superseded', 'dismissed'])
    p = sub.add_parser('tasks', help='List pending important-now items; review excluded by default')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('memories', help='Search derived memory claims (not raw transcript)')
    p.add_argument('query')
    p.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('auto-triage', help='Phase 5 autonomous session triage and signal extraction')
    p.add_argument('--session-id', default=None)
    p.add_argument('--recording-id', default=None)
    p.add_argument('--extract-signals', action='store_true')
    p.add_argument('--paid', action='store_true')
    args = parser.parse_args()
    if args.action == 'mcp':
        from brain2.mcp_server import serve
        serve()
        return
    if args.action == 'serve':
        from brain2.server_api import serve
        serve(args.host, args.port)
        return
    # Read-only MCP startup has no numerical/model dependencies.
    from brain2.mcp_server import CANDIDATES
    candidates = {'A': CANDIDATES[1], 'B': CANDIDATES[2], 'both': 'both'}
    if args.action == 'extract-signals':
        from brain2.signals import run
        result = run(args.session_id, candidates[args.candidate], args.proposals, args.paid)
    elif args.action == 'index-signals':
        from brain2.memory_store import index
        result = index(args.artifact)
    elif args.action == 'item-state':
        from brain2.memory_store import transition
        result = transition(args.item_id, args.state)
    elif args.action in ('tasks', 'memories'):
        from brain2 import memory_store
        if args.action == 'tasks':
            result = memory_store.list_open_tasks(candidates[args.candidate], args.include_review)
        else:
            result = memory_store.search_memories(args.query, candidates[args.candidate], args.include_review)
    elif args.action == 'ingest-dir':
        from brain2.ingest import run
        result = run(args.folder, args.bundle, candidates[args.candidate], args.paid)
    elif args.action == 'review-queue':
        from brain2.store import review_queue
        result = review_queue(candidates[args.candidate])
    elif args.action == 'fit':
        from brain2.calibration import build_models
        result = build_models(args.capture_dir)
    elif args.action == 'import':
        from brain2.audio import import_recording
        result = import_recording(args.wav)
    elif args.action == 'vad':
        from brain2.speech import run
        result = run(args.import_artifact)
    elif args.action == 'sessions':
        from brain2.sessions import run
        result = run(args.speech_artifact)
    elif args.action == 'detect':
        from brain2.detectors import run
        result = run(args.import_artifact, args.model_bundle, candidates[args.candidate])
    elif args.action == 'transcribe':
        from brain2.transcribe import run
        result = run(args.import_artifact, args.sessions_artifact)
    elif args.action == 'join':
        from brain2.attribution import run
        result = run(args.import_artifact, args.transcript_artifact, args.detector_artifact, speech_path=args.speech)
    elif args.action == 'join-v3':
        from brain2.attribution_v3 import run
        result = run(args.import_artifact, args.transcript_artifact, args.detector_artifact, args.speech_artifact)
    elif args.action == 'voiceprint':
        from brain2.voiceprint import run
        result = run(args.import_artifact, args.transcript_artifact, args.speech_artifact, args.gallery)
    elif args.action == 'fuse-voiceprint':
        from brain2.voiceprint_fusion import run
        result = run(args.joined_artifact, args.voiceprint_artifact)
    elif args.action == 'ecapa-enroll':
        from brain2.ecapa_enrollment import build
        result = build()
    elif args.action == 'ecapa-evidence':
        from brain2.ecapa_voiceprint import run
        result = run(args.import_artifact, args.transcript_artifact, args.speech_artifact, args.gallery)
    elif args.action == 'ecapa-resolve':
        from brain2.ecapa_resolution import run
        result = run(args.joined_artifact, args.voiceprint_artifact)
    elif args.action == 'index':
        from brain2.store import index
        index(args.import_artifact, args.sessions_artifact, args.joined_artifacts)
        result = {'indexed': len(args.joined_artifacts)}
    elif args.action == 'diff':
        from brain2.comparison import run
        result = run(args.joined_a, args.joined_b)
    elif args.action in ('search', 'session', 'list', 'correct', 'compare', 'status'):
        from brain2 import store
        if args.action == 'search':
            result = store.search(args.query, candidates[args.candidate], args.include_review)
        elif args.action == 'session':
            result = store.get_session(args.session_id)
        elif args.action == 'list':
            result = store.list_sessions()
        elif args.action == 'status':
            result = store.status()
        elif args.action == 'correct':
            patch = json.loads(args.patch_json) if args.patch_json else {}
            if args.label is not None:
                patch['owner_label'] = args.label
            if args.status is not None:
                patch['status'] = args.status
            store.correction(args.segment_id, patch,
                             '*' if args.candidate == 'both' else candidates[args.candidate])
            result = {'corrected': args.segment_id}
        else:
            store.manual_comparison(args.session_id, candidates.get(args.verdict, args.verdict), args.note)
            result = {'manual_verdict': args.verdict}
    elif args.action == 'auto-triage':
        from brain2 import triage, store
        triage_res = triage.apply_session_triage(session_id=args.session_id, recording_id=args.recording_id)
        signals_res = {}
        if args.extract_signals:
            db = store.connect()
            try:
                if args.session_id:
                    sids = [args.session_id]
                elif args.recording_id:
                    sids = [r['id'] for r in db.execute('SELECT id FROM session WHERE recording_id=?', (args.recording_id,))]
                else:
                    sids = [r['id'] for r in db.execute('SELECT id FROM session ORDER BY id')]
            finally:
                db.close()
            for sid in sids:
                signals_res[sid] = triage.auto_extract_session_signals(sid, paid=args.paid)
        result = {'triage': triage_res, 'signals': signals_res}
    else:
        from brain2.orchestrator import run
        result = run(args.wav, args.model_bundle, candidates[args.candidate], args.paid)
    print(json.dumps(result, default=str, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f'{type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(1)
