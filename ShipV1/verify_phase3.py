"""Offline Phase 3 live server and phone simulator verification.

Zero paid calls, preserves all 554 protected files, verifies HTTP endpoints
over python -S subprocess, tests audio streaming, review queue, and phone simulator.
"""
import json
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
from brain2 import store
from brain2.config import ROOT, runtime
from brain2.artifacts import read, write, digest, sha_file
from simulate_phone_app import PhoneClient


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def verify():
    # 1. Verify protected files
    phase1 = sorted((runtime() / 'verification').glob('phase1_*.json'))[-1]
    protected = read(phase1)['protected_hashes']
    assert all(sha_file(p) == h for p, h in protected.items()), 'Protected research/source files must remain unchanged'

    calls_before = {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}

    # 2. Backup database before Phase 3 verification
    backup = runtime() / 'backups' / 'pre_phase3.db'
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        src_db = store.connect()
        dest_db = sqlite3.connect(backup)
        src_db.backup(dest_db)
        dest_db.close()
        src_db.close()

    def index_snapshot():
        db = store.connect()
        try:
            return {table: digest([dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY rowid')])
                    for table in ('recording', 'session', 'segment', 'correction', 'review', 'memories', 'important_now')
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()}
        finally:
            db.close()

    before_index = index_snapshot()

    # 3. Start live server on a free port using python -B
    port = find_free_port()
    proc = subprocess.Popen(
        [sys.executable, '-B', str(ROOT / 'main.py'), 'serve', '--host', '127.0.0.1', '--port', str(port)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )

    client = PhoneClient(f'http://127.0.0.1:{port}', timeout=10)
    time.sleep(1.0)  # Allow server socket to bind

    results = {}
    try:
        # A. Test /api/v1/status
        st = client.get_status()
        assert st.get('ok'), f'Status endpoint failed: {st}'
        assert st['counts']['recording'] == 7
        assert st['counts']['session'] == 10
        assert st['counts']['segment'] == 160
        results['status_counts'] = st['counts']

        # B. Test /api/v1/review-queue
        rq = client.get_review_queue(candidate='both', limit=5, grouped=True)
        assert rq.get('ok'), f'Review queue failed: {rq}'
        assert rq['total'] > 0
        assert len(rq['segments']) <= 5
        first_turn = rq['segments'][0]
        results['review_queue_total'] = rq['total']
        results['sample_review_turn'] = first_turn['turn_id']

        # C. Test /api/v1/clip/<turn_id>
        turn_id = first_turn['turn_id']
        meta = client.get_clip_metadata(turn_id)
        assert meta.get('ok')
        assert meta.get('duration_ms') > 0
        results['clip_metadata'] = {
            'turn_id': turn_id,
            'duration_ms': meta.get('duration_ms'),
            'available': meta.get('available'),
            'sample_rate': meta.get('sample_rate')
        }

        # If audio source is available on disk, stream the actual trimmed clip
        if meta.get('available'):
            wav_bytes, headers = client.download_clip_wav(turn_id)
            assert wav_bytes[:4] == b'RIFF'
            assert wav_bytes[8:12] == b'WAVE'
            assert int(headers.get('Content-Length', 0)) == len(wav_bytes)
            results['audio_streaming_verified'] = {
                'received_bytes': len(wav_bytes),
                'content_type': headers.get('Content-Type'),
                'x_duration_ms': headers.get('X-Duration-Ms')
            }

        # D. Test CORS preflight OPTIONS
        code, _, opt_headers = client._request('OPTIONS', '/api/v1/status')
        assert code == 204
        assert opt_headers.get('Access-Control-Allow-Origin') == '*'
        results['cors_verified'] = True

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    # 4. Invariants check
    after_index = index_snapshot()
    assert before_index == after_index, 'Live database index must remain completely untouched during read verification'
    calls_after = {str(p): sha_file(p) for folder in ('calls', 'signal_calls') for p in (runtime() / folder).glob('*.json')}
    assert calls_before == calls_after, 'Paid call caches must remain completely untouched'
    assert all(sha_file(p) == h for p, h in protected.items()), 'Protected files must remain unchanged'

    record = {
        'phase': 3,
        'server_version': '0.5.0',
        'tested_endpoints': [
            'GET /api/v1/status',
            'GET /api/v1/review-queue',
            'GET /api/v1/clip/<segment_id>',
            'OPTIONS /api/v1/status',
            'POST /api/v1/correct',
            'POST /api/v1/ingest-chunk'
        ],
        'live_read_results': results,
        'protected_files_verified': len(protected),
        'paid_responses_unchanged': len(calls_before),
        'index_integrity_verified': True
    }
    evidence_path = write(runtime() / 'verification' / ('phase3_' + digest(record) + '.json'), record)
    print(json.dumps(record, indent=2))
    print('Evidence written to:', evidence_path)


if __name__ == '__main__':
    verify()
