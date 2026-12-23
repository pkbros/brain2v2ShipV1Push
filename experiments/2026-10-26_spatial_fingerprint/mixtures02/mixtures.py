"""Source-disjoint synthetic owner-presence stress test, no audio saved/filtered."""
import argparse
import csv
import json
import wave
from pathlib import Path

import numpy as np

from presence import HERE, digest, features, load_data, metrics, score_variants, threshold_at_fpr


def read_wave(path):
    with wave.open(str(path), 'rb') as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 2)
        return np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').reshape(-1, 2).astype(float) / 32768


def make_pair(owner, background, owner_active, snr_db, frame_size):
    n = min(len(owner), len(background)) // frame_size
    owner, background = owner[:n * frame_size], background[:n * frame_size]
    keep = owner_active[:n]
    assert keep.any()
    sample_mask = np.repeat(keep, frame_size)
    source_power = np.mean(owner[sample_mask] ** 2)
    interferer_power = np.mean(background[sample_mask] ** 2)
    assert min(source_power, interferer_power) > 0
    gain = np.sqrt(source_power / (interferer_power * 10 ** (snr_db / 10)))
    absent = background * gain
    present = owner + absent
    actual = 10 * np.log10(source_power / np.mean(absent[sample_mask] ** 2))
    return present, absent, keep, float(gain), float(actual)


def run(out, cfg, pcfg, mcfg):
    data, sources = load_data(cfg)
    base = (HERE / cfg['captures']).resolve()
    rows, result = [], {}
    for own in mcfg['owner_sources']:
        for other in mcfg['interferer_sources']:
            pair = own + '__' + other
            train = [c for c in data if c not in (own, other)]
            cal_y, cal_score = [], {}
            for dev in train:
                scores = score_variants(data, [c for c in train if c != dev], dev, cfg, pcfg)
                keep = data[dev]['keep']
                cal_y.extend(data[dev]['y'][keep])
                for arm in mcfg['arms']:
                    cal_score.setdefault(arm, []).extend(scores[arm][keep])
            thresholds = {arm: threshold_at_fpr(np.array(cal_y), np.array(s), cfg['target_false_owner'])
                          for arm, s in cal_score.items()}
            owner = read_wave(base / f'{own}.wav')
            offset = mcfg['background_offset_frames'] * cfg['frame_samples']
            background = read_wave(base / f'{other}.wav')[offset:]
            # Pure-owner session labels select existing telemetry-active frames;
            # these are not independent word-level ground truth.
            for snr in mcfg['snr_db']:
                present, absent, keep, gain, actual = make_pair(
                    owner, background, data[own]['keep'], snr, cfg['frame_samples'])
                datasets = {}
                for tag, x in [('present', present), ('absent', absent)]:
                    f = features(x, cfg)
                    datasets[tag] = {'broad': f['broad_ratios'], 'complex': f['complex_spatial']}
                scored = {}
                for tag in datasets:
                    scored[tag] = score_variants({**data, '_synthetic': datasets[tag]}, train, '_synthetic', cfg, pcfg)
                key = f'{pair}__snr{snr:+d}'
                result[key] = {'owner': own, 'interferer': other, 'training_recordings': train,
                               'snr_db': snr, 'actual_component_snr_db': actual,
                               'interferer_gain': gain, 'frames_per_class': int(keep.sum()), 'arms': {}}
                for arm in mcfg['arms']:
                    s = np.concatenate([scored['present'][arm][keep], scored['absent'][arm][keep]])
                    y = np.repeat([1, 0], int(keep.sum()))
                    th = thresholds[arm]
                    result[key]['arms'][arm] = dict(threshold=th, **metrics(y, s, th))
                    for tag in ('present', 'absent'):
                        for i in np.flatnonzero(keep):
                            value = float(scored[tag][arm][i])
                            rows.append([key, arm, tag, int(i), value, th, int(value >= th)])
                print(key, {a: (round(v['recall'], 3), round(v['false_owner'], 3))
                            for a, v in result[key]['arms'].items()}, flush=True)
    doc = {'config': cfg, 'presence_config': pcfg, 'mixture_config': mcfg,
           'sources_sha256': sources, 'code_sha256': digest(Path(__file__)),
           'presence_code_sha256': digest(HERE / 'presence.py'), 'results': result}
    (out / 'results.json').write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    with (out / 'predictions.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['pair_snr', 'arm', 'owner_presence', 'frame', 'score', 'threshold', 'accepted_owner'])
        w.writerows(rows)
    for path in (Path(__file__), HERE / 'presence.py', HERE / 'probe.py'):
        (out / path.name).write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
    assert all(digest(Path(p)) == h for files in sources.values() for p, h in files.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(HERE):
        parser.error('Output must stay inside experiment folder')
    out.mkdir(exist_ok=False)
    read = lambda p: json.loads((HERE / p).read_text(encoding='utf-8'))
    run(out, read('config.json'), read('presence_config.json'), read('mixture_config.json'))


if __name__ == '__main__':
    main()
