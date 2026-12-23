"""Fetch pinned small research assets and copy inputs; write only in SOL_AREA."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def download(url, path, expected=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temp = path.with_suffix(path.suffix + '.partial')
        with urllib.request.urlopen(url, timeout=90) as response, temp.open('wb') as out:
            shutil.copyfileobj(response, out)
        if expected and sha(temp) != expected:
            raise RuntimeError(f'Checksum mismatch: {url}')
        temp.rename(path)
    if expected:
        assert sha(path) == expected
    return {'url': url, 'path': str(path.relative_to(HERE)), 'sha256': sha(path), 'bytes': path.stat().st_size}


def main():
    cfg = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    for name in ('temp', 'cache', 'deps', 'inputs', 'models', 'vendor'):
        (HERE / name).mkdir(exist_ok=True)
    env = os.environ.copy()
    env.update({'PYTHONDONTWRITEBYTECODE': '1', 'TEMP': str(HERE / 'temp'),
                'TMP': str(HERE / 'temp'), 'PIP_CACHE_DIR': str(HERE / 'cache' / 'pip'),
                'TORCH_HOME': str(HERE / 'cache' / 'torch'), 'HF_HOME': str(HERE / 'cache' / 'hf')})
    manifest = {'sources': {}, 'downloads': []}
    for name, rel in cfg['sources'].items():
        source = ROOT / rel
        dest = HERE / 'inputs' / source.name
        h = sha(source)
        if not dest.exists():
            shutil.copy2(source, dest)
        assert sha(dest) == h
        manifest['sources'][name] = {'original': str(source), 'copy': str(dest.relative_to(HERE)), 'sha256': h}
        if source.with_suffix('.csv').exists():
            tele = source.with_suffix('.csv')
            dt = dest.with_suffix('.csv')
            if not dt.exists():
                shutil.copy2(tele, dt)
            assert sha(dt) == sha(tele)
            manifest['sources'][name]['telemetry_original'] = str(tele)
            manifest['sources'][name]['telemetry_sha256'] = sha(tele)
    pinned = cfg['model']
    code_base = f"https://raw.githubusercontent.com/{pinned['code_repo']}/{pinned['code_revision']}"
    for filename in ['README.md', 'model/tfgridnet_encoder.py', 'improved_model/GridnetAttnHead.py',
                     'improved_model/TFgridnet.py', 'improved_model/USEF_TFGridnet.py']:
        manifest['downloads'].append(download(f'{code_base}/{filename}', HERE / 'vendor' / filename))
    manifest['downloads'].append(download(pinned['checkpoint_url'], HERE / 'models' / 'improved-monaural.pt', pinned['sha256']))
    # --target, --no-deps, --no-compile and redirected cache/temp keep the parent
    # venv unchanged. Only the inference modules of ESPnet are imported.
    if not (HERE / 'deps' / 'espnet2').exists():
        subprocess.run([sys.executable, '-B', '-m', 'pip', 'install', '--disable-pip-version-check',
                        '--no-deps', '--no-compile', '--target', str(HERE / 'deps'),
                        '--cache-dir', str(HERE / 'cache' / 'pip'),
                        'espnet==202412', 'torch-complex==0.4.4', 'typeguard==2.13.3'],
                       cwd=HERE, env=env, check=True)
    (HERE / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Prepared sources:', len(manifest['sources']))
    print('Checkpoint SHA-256:', sha(HERE / 'models' / 'improved-monaural.pt'))
    print('All copies and dependencies confined to', HERE)


if __name__ == '__main__':
    main()
