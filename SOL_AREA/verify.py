"""Check source preservation and repeatability without loading the network."""
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from experiment import HERE, digest


def main():
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    checked = 0
    for source in manifest['sources'].values():
        assert digest(source['original']) == source['sha256']
        assert digest(HERE / source['copy']) == source['sha256']
        checked += 1
        if 'telemetry_original' in source:
            assert digest(source['telemetry_original']) == source['telemetry_sha256']
            assert digest((HERE / source['copy']).with_suffix('.csv')) == source['telemetry_sha256']
            checked += 1
    for download in manifest['downloads']:
        assert digest(HERE / download['path']) == download['sha256']
    a, b = HERE / 'run02', HERE / 'run03'
    ra, rb = [json.loads((p / 'results.json').read_text(encoding='utf-8')) for p in [a, b]]
    for r in [ra, rb]:
        assert r['model_state_sha256_before'] == r['model_state_sha256_after']
        del r['inference_seconds']  # Wall-clock timing is deliberately not deterministic.
    assert ra == rb
    assert (a / 'scores.csv').read_bytes() == (b / 'scores.csv').read_bytes()
    wavs = sorted(a.glob('*.extracted.wav'))
    for path in wavs:
        xa, sr_a = sf.read(path, dtype='float32')
        xb, sr_b = sf.read(b / path.name, dtype='float32')
        assert sr_a == sr_b
        np.testing.assert_array_equal(xa, xb)
    with (a / 'scores.csv').open(encoding='utf-8') as f:
        score_rows = sum(1 for _ in f) - 1
    summary = {'original_audio_and_telemetry_unchanged': checked,
               'download_checksums_match': len(manifest['downloads']),
               'results_match_except_timing': True, 'score_rows_byte_identical': score_rows,
               'extracted_waveforms_sample_identical': len(wavs), 'model_state_unchanged': True}
    out = HERE / 'verification.json'
    content = json.dumps(summary, indent=2) + '\n'
    if out.exists():
        assert out.read_text(encoding='utf-8') == content
    else:
        out.write_text(content, encoding='utf-8')
    print(content)


if __name__ == '__main__':
    main()
