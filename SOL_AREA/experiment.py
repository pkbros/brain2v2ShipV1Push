"""Frozen pretrained TSE enrollment smoke test. All outputs stay in SOL_AREA."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
for key, sub in [('TORCH_HOME', 'torch'), ('HF_HOME', 'hf'), ('NUMBA_CACHE_DIR', 'numba')]:
    os.environ[key] = str(HERE / 'cache' / sub)
sys.path.insert(0, str(HERE / 'deps'))
sys.path.insert(0, str(HERE / 'vendor'))

import numpy as np


def read_config():
    return json.loads((HERE / 'config.json').read_text(encoding='utf-8'))


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def state_digest(model):
    h = hashlib.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        h.update(name.encode())
        h.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    return h.hexdigest()


def load_model(cfg):
    import torch
    from model.tfgridnet_encoder import TFGridNet_encoder
    from improved_model.GridnetAttnHead import GridNetBlock_attnhead
    from improved_model.USEF_TFGridnet import Tar_Model

    torch.set_num_threads(cfg['torch_threads'])
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    encoder = TFGridNet_encoder(num_ch=2, n_fft=128, stride=64, num_blocks=1, binaural=False)
    head = GridNetBlock_attnhead(layer_num=2, pooling_size=1, stride=1,
                                return_clean_dvec=False, out_dim=0, refine_layer_num=2,
                                fusion_shortcut=[0, 1], cut_pos=True)
    model = Tar_Model(n_freqs=65, hidden_channels=64, n_head=4, emb_dim=64,
                      emb_ks=1, emb_hs=1, num_layers=3, encoder=encoder,
                      encoder_head=head, train_encoder=False, train_encoder_head=False)
    checkpoint = HERE / 'models' / 'improved-monaural.pt'
    assert digest(checkpoint) == cfg['model']['sha256']
    state = torch.load(checkpoint, map_location='cpu', weights_only=True)
    model.load_state_dict(state['state_dict'], strict=True)
    model.eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    print('Loaded frozen parameters:', sum(p.numel() for p in model.parameters()), flush=True)
    return model


def load_audio(path, rate):
    import soundfile as sf
    from scipy.signal import resample_poly
    x, sr = sf.read(path, dtype='float32', always_2d=True)
    # Mono checkpoint: select TOP only, never sum microphones.
    x = x[:, 1] if x.shape[1] == 2 else x[:, 0]
    if sr != rate:
        assert sr == 48000 and rate == 16000
        x = resample_poly(x, 1, 3).astype(np.float32)
    return x


def active_mask(path, start, end):
    flags = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('F,'):
            flags.append(int(line.split(',')[9]))
    return np.array(flags[int(round(start * 20)):int(round(end * 20))], dtype=bool)


def energy_retention(input_audio, output_audio, frame):
    n = min(len(input_audio), len(output_audio)) // frame
    x = input_audio[:n * frame].reshape(n, frame)
    y = output_audio[:n * frame].reshape(n, frame)
    return 10 * np.log10((np.mean(y ** 2, axis=1) + 1e-20) /
                         (np.mean(x ** 2, axis=1) + 1e-20))


def si_sdr(estimate, reference):
    n = min(len(estimate), len(reference))
    e, r = estimate[:n].astype(float), reference[:n].astype(float)
    e, r = e - e.mean(), r - r.mean()
    projection = r * (np.dot(e, r) / max(1e-20, np.dot(r, r)))
    return float(10 * np.log10((np.dot(projection, projection) + 1e-20) /
                               (np.dot(e - projection, e - projection) + 1e-20)))


def threshold(scores, false_owner):
    neg = np.sort(np.asarray(scores))[::-1]
    if not len(neg):
        raise ValueError('Need dev negative frames')
    return float(np.nextafter(neg[int(np.floor(len(neg) * false_owner))], np.inf))


def add_at_snr(target, nuisance, snr_db):
    assert len(target) == len(nuisance)
    p, q = float(np.mean(target ** 2)), float(np.mean(nuisance ** 2))
    assert min(p, q) > 1e-20
    scale = np.sqrt(p / (q * 10 ** (snr_db / 10)))
    return target + nuisance * scale, nuisance * scale


def infer(model, audio, positive, negative):
    import torch
    started = time.perf_counter()
    tensor = lambda a: torch.from_numpy(np.asarray(a, dtype=np.float32).copy())[None, None]
    with torch.inference_mode():
        embedding, _, _ = model.encoder_pos_neg(tensor(positive), tensor(negative), recons=False)
        estimate = model(tensor(audio), embedding).reshape(-1).cpu().numpy()
    assert len(estimate) == len(audio), (len(estimate), len(audio))
    assert np.isfinite(estimate).all()
    return estimate, time.perf_counter() - started


def prepare(out, cfg):
    import soundfile as sf
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    clips, masks = {}, {}
    for key, source in manifest['sources'].items():
        x = load_audio(HERE / source['copy'], cfg['sample_rate'])
        lo, hi = cfg['ranges_seconds'][key]
        clips[key] = x[int(lo * cfg['sample_rate']):int(hi * cfg['sample_rate'])]
        assert len(clips[key]) == int((hi - lo) * cfg['sample_rate'])
        if key.endswith(('test', 'dev')):
            masks[key] = active_mask((HERE / source['copy']).with_suffix('.csv'), lo, hi)
        sf.write(out / f'{key}.input.wav', clips[key], cfg['sample_rate'], subtype='FLOAT')
        if key == 'other_test':
            lo2, hi2 = cfg['ranges_seconds']['other_reference']
            clips['other_reference'] = x[int(lo2 * cfg['sample_rate']):int(hi2 * cfg['sample_rate'])]
            sf.write(out / 'other_reference.input.wav', clips['other_reference'], cfg['sample_rate'], subtype='FLOAT')
    return clips, masks, manifest


def run(out, cfg):
    import soundfile as sf
    import torch
    from sklearn.metrics import roc_auc_score

    clips, masks, manifest = prepare(out, cfg)
    if cfg.get('reference_mode', 'paired_noise') == 'speech_contrast':
        owner_pos, owner_neg = add_at_snr(clips['enrollment'], clips['other_reference'], cfg['reference_noise_snr_db'])
        friend_pos, friend_neg = add_at_snr(clips['other_reference'], clips['enrollment'], cfg['reference_noise_snr_db'])
    else:
        owner_pos, owner_neg = add_at_snr(clips['enrollment'], clips['nuisance'], cfg['reference_noise_snr_db'])
        friend_pos, friend_neg = add_at_snr(clips['other_reference'], clips['nuisance'], cfg['reference_noise_snr_db'])
    # The chosen small pretrained architecture explicitly REQUIRES positive and
    # negative references. Construct a paired nuisance-controlled reference here.
    # This is not the same as a single-reference Personal VAD deployment test.
    mix, other_component = add_at_snr(clips['owner_test'], clips['other_test'], cfg['synthetic_snr_db'])
    clips['overlap'] = mix
    sf.write(out / 'overlap.input.wav', mix, cfg['sample_rate'], subtype='FLOAT')
    sf.write(out / 'overlap.owner_component.wav', clips['owner_test'], cfg['sample_rate'], subtype='FLOAT')
    sf.write(out / 'overlap.other_component.wav', other_component, cfg['sample_rate'], subtype='FLOAT')
    for name, x in [('owner_positive_reference', owner_pos), ('owner_negative_reference', owner_neg),
                    ('friend_positive_reference', friend_pos), ('friend_negative_reference', friend_neg)]:
        sf.write(out / f'{name}.wav', x, cfg['sample_rate'], subtype='FLOAT')
    model = load_model(cfg)
    before = state_digest(model)
    cases = [(k, 'owner') for k in ['owner_dev', 'other_dev', 'owner_test', 'other_test', 'overlap']]
    cases += [(k, 'friend') for k in ['owner_test', 'other_test', 'overlap']]
    scores, estimates, times = {}, {}, {}
    for name, reference in cases:
        key = f'{name}__reference_{reference}'
        pos, neg = (owner_pos, owner_neg) if reference == 'owner' else (friend_pos, friend_neg)
        y, seconds = infer(model, clips[name], pos, neg)
        estimates[key], times[key] = y, seconds
        scores[key] = energy_retention(clips[name], y, cfg['frame_samples'])
        sf.write(out / f'{key}.extracted.wav', y, cfg['sample_rate'], subtype='FLOAT')
        print(key, f'{seconds:.2f}s CPU, retention median={np.median(scores[key]):.2f} dB', flush=True)
    th = threshold(scores['other_dev__reference_owner'][masks['other_dev']], cfg['target_false_owner'])
    classification = {}
    for split in ['dev', 'test']:
        pos = scores[f'owner_{split}__reference_owner'][masks[f'owner_{split}']]
        neg = scores[f'other_{split}__reference_owner'][masks[f'other_{split}']]
        tp, fp = int((pos >= th).sum()), int((neg >= th).sum())
        classification[split] = {'owner_frames': len(pos), 'negative_frames': len(neg), 'tp': tp, 'fp': fp,
                                 'owner_recall': tp / len(pos), 'false_owner': fp / len(neg),
                                 'owner_precision': tp / (tp + fp) if tp + fp else None,
                                 'auc': float(roc_auc_score(np.r_[np.ones(len(pos)), np.zeros(len(neg))], np.r_[pos, neg]))}
    extraction = {}
    for reference in ('owner', 'friend'):
        est = estimates[f'overlap__reference_{reference}']
        extraction[reference] = {
            'si_sdr_vs_owner_db': si_sdr(est, clips['owner_test']),
            'si_sdr_vs_other_db': si_sdr(est, other_component),
            'owner_si_sdr_improvement_db': si_sdr(est, clips['owner_test']) - si_sdr(mix, clips['owner_test']),
            'other_si_sdr_improvement_db': si_sdr(est, other_component) - si_sdr(mix, other_component)}
    after = state_digest(model)
    assert before == after, 'Model weights/buffers changed'
    source_unchanged = all(digest(s['original']) == s['sha256'] and
                           ('telemetry_original' not in s or digest(s['telemetry_original']) == s['telemetry_sha256'])
                           for s in manifest['sources'].values())
    assert source_unchanged
    report = {'config': cfg, 'manifest': manifest, 'code_sha256': digest(Path(__file__)),
              'torch_version': torch.__version__, 'model_parameters': sum(p.numel() for p in model.parameters()),
              'model_state_sha256_before': before, 'model_state_sha256_after': after,
              'source_unchanged': source_unchanged, 'threshold_retention_db': th,
              'classification': classification, 'synthetic_extraction': extraction,
              'inference_seconds': times,
              'score_medians_db': {k: float(np.median(s)) for k, s in scores.items()}}
    (out / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    with (out / 'scores.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['clip_reference', 'frame', 'start_seconds', 'retention_db', 'accepted_owner_at_dev_threshold'])
        for k, s in scores.items():
            writer.writerows([k, i, i * 0.05, float(v), int(v >= th)] for i, v in enumerate(s))
    (out / 'experiment_snapshot.py').write_text(Path(__file__).read_text(encoding='utf-8'), encoding='utf-8')
    print(json.dumps({'classification': classification, 'extraction': extraction, 'frozen_state': before == after}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'run'])
    parser.add_argument('output', nargs='?', type=Path)
    args = parser.parse_args()
    cfg = read_config()
    if args.action == 'check':
        model = load_model(cfg)
        print('Strict checkpoint load OK; state', state_digest(model))
        return
    if args.output is None:
        parser.error('run requires a new output directory')
    out = args.output.resolve()
    if not out.is_relative_to(HERE):
        parser.error('Outputs must remain inside SOL_AREA')
    out.mkdir(exist_ok=False)
    run(out, cfg)


if __name__ == '__main__':
    main()
