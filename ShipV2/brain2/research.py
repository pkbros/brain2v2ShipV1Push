"""Research-data layout helpers: which participant a recording belongs to, and their enrollment.

Research recordings are scored against the participant who wore the pendant, never against
the account owner. The subject is taken from the directory layout first, then from the
pendant filename tag, so a file moved between folders is still attributed correctly.
"""
import re
from pathlib import Path
from .config import ROOT

DATA = (ROOT / 'research_data') if (ROOT / 'research_data').exists() else (ROOT.parent / 'ShipV1' / 'research_data')
MODES = ('enroll', 'test')

# REC_<seq>_<epoch_ms>_<subject>_<mode>.wav  /  ENROLL_<epoch_ms>_<subject>_<mode>.wav
_TAG = re.compile(r'^(?:REC_\d+_\d+|ENROLL_\d+)_([A-Za-z0-9_-]+)_(enroll|test)$', re.IGNORECASE)


def parse_research_filename(name):
    """Return (subject, mode) from a pendant/enroll filename, or (None, None)."""
    stem = Path(name).stem
    match = _TAG.match(stem)
    if match and match.group(1) != 'unknown':
        return match.group(1), match.group(2).lower()
    return None, None


def subject_from_source(path):
    """Participant tag for a research recording, or None for a normal account recording."""
    p = Path(path).resolve()
    try:
        rel = p.relative_to(DATA)
    except ValueError:
        rel = None
    if rel and len(rel.parts) >= 3 and rel.parts[1] in MODES and rel.parts[0] != 'unknown':
        return rel.parts[0]
    subj, _ = parse_research_filename(p.name)
    return subj


def enroll_wav(subject):
    """The latest enrollment recording for a participant, or None if they have none."""
    folder = DATA / subject / 'enroll'
    if not folder.is_dir():
        return None
    files = sorted(folder.glob('*.wav'))
    return files[-1] if files else None
