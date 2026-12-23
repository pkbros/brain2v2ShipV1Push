"""Independent candidate score streams from a frozen, explicitly selected bundle."""
from .artifacts import read, sha_file, stage
from .config import ROOT


def run(import_path, bundle_path, candidate):
    from . import argon
    from .audio import features
    recording = read(import_path)['data']
    from .audio import require_source
    require_source(recording)
    if candidate not in argon.ARMS:
        raise ValueError('Unknown detector candidate')
    frozen = read(bundle_path)
    if frozen['implementation_sha256'] != sha_file(ROOT / 'brain2' / 'argon.py'):
        raise ValueError('Detector code differs from frozen bundle; refit explicitly')
    held_out = frozen['held_out'].get(recording['sha256'])
    selected = held_out or frozen['deployment']
    if recording['sha256'] in selected['training_hashes']:
        raise ValueError('Training-source inference refused without held-out bundle')

    def build():
        scores = argon.scores(features(recording['source']), selected['model'])
        return {'recording_id': recording['recording_id'], 'candidate': candidate,
                'bundle_sha256': sha_file(bundle_path), 'evaluation': 'held-out' if held_out else 'new-recording',
                'frame_ms': 50, 'inference_activity_gate': False,
                'lookahead_ms': 0 if candidate == argon.ARMS[0] else 150,
                'threshold': selected['thresholds'][candidate], 'scores': scores[candidate].tolist(),
                'tail_ms_unscored': recording['duration_ms'] % 50}

    return stage('detectors.predict', {'import': read(import_path)['id'],
                 'bundle': sha_file(bundle_path), 'algorithm': frozen['implementation_sha256'],
                 'candidate': candidate}, build)
