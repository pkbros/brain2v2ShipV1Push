"""One configuration switchboard. No parent environment file side effects."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env():
    path = ROOT / '.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('\"\''))


def get(name, default, cast=str):
    load_env()
    return cast(os.environ.get('SHIPV1_' + name, default))


def runtime():
    p = Path(get('RUNTIME', '.runtime'))
    p = (ROOT / p).resolve() if not p.is_absolute() else p.resolve()
    allowed = (ROOT, ROOT.parent)
    if not any(p.is_relative_to(a) and p != a for a in allowed):
        raise ValueError('SHIPV1_RUNTIME must be a subdirectory of ShipV2 or ShipV1')
    p.mkdir(parents=True, exist_ok=True)
    return p
