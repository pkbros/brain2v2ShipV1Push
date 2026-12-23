"""ShipV2 CLI: Unified single-candidate blended spatial + joint session-cluster ECAPA pipeline."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def _default_port():
    try:
        return int(os.environ.get('PORT', 8765))
    except ValueError:
        return 8765


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('mcp', help='Local read-only stdio MCP; no cloud calls')
    p = sub.add_parser('serve', help='Local HTTP API server for companion app ingestion and review')
    # Host/port default from the environment: SHIPV1_HOST=0.0.0.0 and PORT=8080
    # in Docker/Cloud Run; loopback 127.0.0.1:8765 locally.
    p.add_argument('--host', default=os.environ.get('SHIPV1_HOST', '127.0.0.1'))
    p.add_argument('--port', type=int, default=_default_port())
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
    p = sub.add_parser('transcribe', help='PAID: one cached Vertex call per session')
    p.add_argument('import_artifact')
    p.add_argument('sessions_artifact')
    p = sub.add_parser('join-v3', help='V3 spatial adapter; cached inputs only')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('detector_artifact')
    p.add_argument('speech_artifact')
    p = sub.add_parser('ecapa-enroll', help='Build/reuse local four-source ECAPA registration; no training/download')
    p = sub.add_parser('ecapa-evidence', help='Offline all-cluster ECAPA diagnostics')
    p.add_argument('import_artifact')
    p.add_argument('transcript_artifact')
    p.add_argument('speech_artifact')
    p.add_argument('gallery')
    p = sub.add_parser('ecapa-resolve', help='V2 Joint Single-Wearer + Split-Cluster Merge resolution')
    p.add_argument('joined_artifact')
    p.add_argument('voiceprint_artifact')
    p = sub.add_parser('index')
    p.add_argument('import_artifact')
    p.add_argument('sessions_artifact')
    p.add_argument('joined_artifacts', nargs='+')
    p = sub.add_parser('search')
    p.add_argument('query')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('session')
    p.add_argument('session_id')
    p = sub.add_parser('list')
    sub.add_parser('status', help='Store counts, saved API calls and token usage')
    p = sub.add_parser('correct', help='Human correction overlay')
    p.add_argument('segment_id')
    p.add_argument('patch_json', nargs='?')
    p.add_argument('--label', choices=['owner', 'other', 'uncertain', 'overlap', 'noise'])
    p.add_argument('--status', choices=['accepted', 'needs_review', 'rejected'])
    p = sub.add_parser('ingest-dir', help='Ingest paired REC WAV/CSV files through ShipV2; cache-only unless --paid')
    p.add_argument('folder')
    p.add_argument('bundle', nargs='?')
    p.add_argument('--paid', action='store_true')
    p = sub.add_parser('review-queue', help='List unresolved segments and correction commands')
    p = sub.add_parser('run', help='Full ShipV2 pipeline; cache-only unless --paid')
    p.add_argument('wav')
    p.add_argument('model_bundle', nargs='?')
    p.add_argument('--paid', action='store_true', help='Explicitly permit cached Vertex transcription')
    p = sub.add_parser('extract-signals', help='Semantic proposals from one session')
    p.add_argument('session_id')
    p.add_argument('proposals', nargs='?')
    p.add_argument('--paid', action='store_true')
    p = sub.add_parser('index-signals', help='Validate/gate and index a signals.extract artifact')
    p.add_argument('artifact')
    p = sub.add_parser('item-state', help='Explicit human lifecycle update')
    p.add_argument('item_id')
    p.add_argument('state', choices=['done', 'superseded', 'dismissed'])
    p = sub.add_parser('tasks', help='List pending important-now items')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('memories', help='Search derived memory claims')
    p.add_argument('query')
    p.add_argument('--include-review', action='store_true')
    p = sub.add_parser('auto-triage', help='Autonomous session triage and signal extraction')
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

    from brain2.detectors import CANDIDATE
    if args.action == 'extract-signals':
        from brain2.signals import run
        result = run(args.session_id, CANDIDATE, args.proposals, args.paid)
    elif args.action == 'index-signals':
        from brain2.memory_store import index
        result = index(args.artifact)
    elif args.action == 'item-state':
        from brain2.memory_store import transition
        result = transition(args.item_id, args.state)
    elif args.action in ('tasks', 'memories'):
        from brain2 import memory_store
        if args.action == 'tasks':
            result = memory_store.list_open_tasks('both', args.include_review)
        else:
            result = memory_store.search_memories(args.query, 'both', args.include_review)
    elif args.action == 'ingest-dir':
        from brain2.ingest import run
        result = run(args.folder, args.bundle, CANDIDATE, args.paid)
    elif args.action == 'review-queue':
        from brain2.store import review_queue
        result = review_queue('both')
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
        result = run(args.import_artifact, args.model_bundle, CANDIDATE)
    elif args.action == 'transcribe':
        from brain2.transcribe import run
        result = run(args.import_artifact, args.sessions_artifact)
    elif args.action == 'join-v3':
        from brain2.attribution_v3 import run
        result = run(args.import_artifact, args.transcript_artifact, args.detector_artifact, args.speech_artifact)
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
    elif args.action in ('search', 'session', 'list', 'correct', 'status'):
        from brain2 import store
        if args.action == 'search':
            result = store.search(args.query, 'both', args.include_review)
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
            store.correction(args.segment_id, patch, '*')
            result = {'corrected': args.segment_id}
    elif args.action == 'auto-triage':
        from brain2 import triage
        res_triage = triage.apply_session_triage(session_id=args.session_id, recording_id=args.recording_id)
        res_signals = {}
        if args.extract_signals and args.session_id:
            res_signals = triage.auto_extract_session_signals(args.session_id, paid=args.paid)
        result = {'triage': res_triage, 'signals': res_signals}
    elif args.action == 'run':
        from brain2.orchestrator import run
        from brain2.ingest import default_bundle
        bundle = args.model_bundle or default_bundle()
        result = run(args.wav, bundle, CANDIDATE, paid=args.paid)
    else:
        raise ValueError('Unknown action')
    print(json.dumps(result, indent=2, default=str))


if __name__ == '__main__':
    main()
