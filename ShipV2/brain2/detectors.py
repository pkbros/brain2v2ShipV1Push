"""Unified V2 blended spatial detector stream from the frozen dual-mic bundle.

Combines the 0 ms bilateral edge filter and the 150 ms anchored lookahead filter
into a single threshold-centered spatial margin stream (`brain2_v2_blended`),
eliminating duplicate A/B candidate runs and halving downstream signal LLM calls.
"""
import numpy as np
from .artifacts import read, sha_file, stage
from .config import ROOT

CANDIDATE = 'brain2_v2_blended'
ARMS = (CANDIDATE,)


def run(import_path, bundle_path, candidate=CANDIDATE):
    from . import argon
    from .audio import features, require_source
    recording = read(import_path)['data']
    require_source(recording)
    if candidate not in (CANDIDATE, 'both', *argon.ARMS):
        raise ValueError(f'Unknown detector candidate: {candidate}')
    frozen = read(bundle_path)
    if frozen['implementation_sha256'] != sha_file(ROOT / 'brain2' / 'argon.py'):
        raise ValueError('Detector code differs from frozen bundle; refit explicitly')
    held_out = frozen['held_out'].get(recording['sha256'])
    selected = held_out or frozen['deployment']
    if recording['sha256'] in selected['training_hashes']:
        raise ValueError('Training-source inference refused without held-out bundle')

    def build():
        raw = argon.scores(features(recording['source']), selected['model'])
        arm0, arm1 = argon.ARMS
        th0 = float(selected['thresholds'][arm0])
        th1 = float(selected['thresholds'][arm1])
        m0 = np.asarray(raw[arm0], dtype=float) - th0
        m1 = np.asarray(raw[arm1], dtype=float) - th1
        blended = 0.5 * m0 + 0.5 * m1
        return {
            'recording_id': recording['recording_id'],
            'candidate': CANDIDATE,
            'bundle_sha256': sha_file(bundle_path),
            'evaluation': 'held-out' if held_out else 'new-recording',
            'frame_ms': 50,
            'inference_activity_gate': False,
            'lookahead_ms': 75,
            'threshold': 0.0,
            'component_thresholds': {arm0: th0, arm1: th1},
            'scores': blended.tolist(),
            'tail_ms_unscored': recording['duration_ms'] % 50,
        }

    return stage('detectors.predict_v2', {
        'import': read(import_path)['id'],
        'bundle': sha_file(bundle_path),
        'algorithm': frozen['implementation_sha256'],
        'candidate': CANDIDATE,
    }, build)
