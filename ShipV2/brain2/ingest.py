"""Sequential SD/capture ingestion. Completion is keyed by source and pipeline inputs."""
from pathlib import Path
from .artifacts import read, sha_file, digest
from .config import runtime, get
from .detectors import ARMS, CANDIDATE
from . import store
import json


def indexed(db, source_sha, selected):
    """Recognize V2 projections created by run as well as ingest-dir receipts."""
    for rec in db.execute('SELECT id,data FROM recording'):
        if json.loads(rec['data']).get('sha256') != source_sha:
            continue
        sessions = [r[0] for r in db.execute('SELECT id FROM session WHERE recording_id=?', (rec['id'],))]
        if not sessions:
            return False
        for sid in sessions:
            for c in selected:
                rows = db.execute('SELECT data FROM segment WHERE session_id=? AND candidate=?', (sid, c)).fetchall()
                if not rows:
                    return False
        return True
    return False


def default_bundle():
    path = get('MODEL_BUNDLE', '')
    if path:
        return Path(path).resolve(strict=True)
    from .config import ROOT
    files = sorted((runtime() / 'models').glob('*.json'))
    # Only frozen spatial bundles have arms; never choose an enrollment metadata file.
    files = [p for p in files if read(p).get('algorithm') == 'argon-exp06-frozen-v1']
    if not files and (ROOT / '.runtime' / 'models').exists():
        repo_files = sorted((ROOT / '.runtime' / 'models').glob('*.json'))
        files = [p for p in repo_files if read(p).get('algorithm') == 'argon-exp06-frozen-v1']
    if len(files) != 1:
        raise ValueError('Supply bundle.json or set SHIPV1_MODEL_BUNDLE to the frozen spatial bundle')
    return files[0]


def run(folder, bundle=None, candidate='both', paid=False, wall_start_ms=None):
    from .orchestrator import run as pipeline
    folder = Path(folder).resolve(strict=True)
    if not folder.is_dir():
        raise ValueError('ingest-dir requires a directory')
    bundle = Path(bundle).resolve(strict=True) if bundle else default_bundle()
    selected = ARMS if candidate in ('both', CANDIDATE) else (candidate,)
    if any(c not in ARMS for c in selected):
        raise ValueError('Unknown candidate')
    db = store.connect()
    db.execute('CREATE TABLE IF NOT EXISTS ingest_complete(key TEXT PRIMARY KEY, manifest TEXT NOT NULL)')
    db.commit()
    results = []
    try:
        for wav in sorted(folder.glob('REC_*.wav')):
            csv = wav.with_suffix('.csv')
            if not csv.exists():
                results.append({'source': str(wav), 'status': 'missing_csv'})
                continue
            # Receipts include bundle/telemetry. Directly indexed V4 sources also
            # qualify for SHA-based dedup; explicit run is the reprocessing path.
            source_sha = sha_file(wav)
            key = digest(['v2-blended-joint-cluster', source_sha, sha_file(csv), sha_file(bundle), list(selected)])
            if indexed(db, source_sha, selected) or db.execute('SELECT 1 FROM ingest_complete WHERE key=?', (key,)).fetchone():
                results.append({'source': str(wav), 'status': 'already_indexed'})
                continue
            result = pipeline(wav, bundle, candidate, paid, wall_start_ms=wall_start_ms)
            with db:
                db.execute('INSERT OR IGNORE INTO ingest_complete VALUES(?,?)', (key, result['run_manifest']))
            results.append({'source': str(wav), 'status': 'indexed', 'run_manifest': result['run_manifest']})
    finally:
        db.close()
    return {'recordings': results, 'pipeline_version': 'v2-blended-joint-cluster'}


def ingest_file(wav, csv=None, bundle=None, candidate='both', paid=False, wall_start_ms=None):
    from .orchestrator import run as pipeline
    wav = Path(wav).resolve(strict=True)
    bundle = Path(bundle).resolve(strict=True) if bundle else default_bundle()
    selected = ARMS if candidate in ('both', CANDIDATE) else (candidate,)
    if any(c not in ARMS for c in selected):
        raise ValueError('Unknown candidate')
    if csv is not None:
        csv = Path(csv).resolve(strict=True)
    else:
        sibling = wav.with_suffix('.csv')
        csv = sibling if sibling.exists() else None
    source_sha = sha_file(wav)
    db = store.connect()
    outcome = None
    try:
        db.execute('CREATE TABLE IF NOT EXISTS ingest_complete(key TEXT PRIMARY KEY, manifest TEXT NOT NULL)')
        db.commit()
        key = digest(['v2-blended-joint-cluster', source_sha, sha_file(csv) if csv else 'no_csv', sha_file(bundle), list(selected)])
        rec_id = source_sha[:20]
        if indexed(db, source_sha, selected) or db.execute('SELECT 1 FROM ingest_complete WHERE key=?', (key,)).fetchone():
            outcome = {'source': str(wav), 'status': 'already_indexed', 'recording_id': rec_id}
        else:
            result = pipeline(wav, bundle, candidate, paid, wall_start_ms=wall_start_ms)
            with db:
                db.execute('INSERT OR IGNORE INTO ingest_complete VALUES(?,?)', (key, result['run_manifest']))
            from . import triage
            triage_res = triage.apply_session_triage(recording_id=rec_id)
            session_rows = db.execute('SELECT id FROM session WHERE recording_id=?', (rec_id,)).fetchall()
            signals_res = {r['id']: triage.auto_extract_session_signals(r['id'], selected, paid=paid) for r in session_rows}
            outcome = {'source': str(wav), 'status': 'indexed', 'recording_id': rec_id,
                    'run_manifest': result['run_manifest'], 'pipeline_version': 'v2-blended-joint-cluster',
                    'triage': triage_res, 'signals': signals_res}
    finally:
        db.close()
    from .cloud_sync import push_to_persist
    push_to_persist(strict=True)
    return outcome
