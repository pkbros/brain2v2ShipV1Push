"""Brain2 v2 — shared env bootstrap for tools (stdlib only).

- Loads repo-root .env (user overrides win over file values).
- Points heavy-model caches at repo .modelcache/ (D:, not C:) unless the
  user already set TORCH_HOME / HF_HOME elsewhere.
Import FIRST in any tool that touches torch / HF Hub:
    import b2env  # noqa: F401  (same dir, no install needed)
"""

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    for cand in (os.path.join(ROOT, ".env"), os.path.join(os.getcwd(), ".env")):
        try:
            with open(cand) as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
            break
        except OSError:
            continue
    os.environ.setdefault("TORCH_HOME",
                          os.path.join(ROOT, ".modelcache", "torch"))
    os.environ.setdefault("HF_HOME",
                          os.path.join(ROOT, ".modelcache", "hf"))
    for var in ("TORCH_HOME", "HF_HOME"):
        os.makedirs(os.environ[var], exist_ok=True)


load()
