"""Content-addressed immutable JSON artifacts; UTF-8 and atomic writes."""

import hashlib
import json
import os
from pathlib import Path
from .config import ROOT, runtime


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    path = Path(path).resolve()
    if not any(path.is_relative_to(a) for a in (ROOT, ROOT.parent)):
        raise ValueError('Writes outside ShipV1/ShipV2 are forbidden')
    data = encoded(value)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f'Refusing to overwrite immutable artifact: {path}')
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return path


def stage(name, inputs, build):
    # Changing this stage's implementation invalidates its descendants, not peers.
    code = ROOT / 'brain2' / (name.split('.')[0] + '.py')
    key = digest({'stage': name, 'schema': 1, 'inputs': inputs,
                  'code': sha_file(code)})
    p = runtime() / 'artifacts' / name / (key + '.json')
    if not p.exists():
        write(p, {'schema_version': 1, 'stage': name, 'id': key,
                  'inputs': inputs, 'data': build()})
    return p
