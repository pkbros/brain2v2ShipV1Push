"""Thin composition only. Candidate selects the SAME graph, not a code fork."""
from pathlib import Path
from . import audio, speech, sessions, detectors, transcribe, attribution_v3, attribution_v4, comparison, store
from .argon import ARMS
from .artifacts import digest, read, runtime, write


def owner_gallery(source):
    """Which registration this recording must be scored against.

    A research participant is compared to their own enrollment, never to the account
    owner. Anything else (normal phone capture) keeps the account-owner registration.
    Returns (gallery_path, subject_or_None).
    """
    from . import ecapa_enrollment
    from .research import subject_from_source
    subject = subject_from_source(source)
    if subject:
        return ecapa_enrollment.build_subject(subject)[0], subject
    return ecapa_enrollment.build()[0], None


def run(source, bundle, candidate='both', paid=False, wall_start_ms=None, gallery=None):
    selected = ARMS if candidate == 'both' else (candidate,)
    if any(c not in ARMS for c in selected):
        raise ValueError('Unknown pipeline candidate')
    imported = audio.import_recording(source, wall_start_ms=wall_start_ms)
    voiced = speech.run(imported)
    session_path = sessions.run(voiced)
    detector_paths = {c: detectors.run(imported, bundle, c) for c in selected}
    result = {'schema_version': 1, 'import': str(imported), 'speech': str(voiced),
              'sessions': str(session_path), 'detectors': {c: str(p) for c, p in detector_paths.items()},
              'transcripts': [], 'pipelines': {}, 'comparisons': [], 'manual_winner': 'not_evaluated',
              'paid_enabled': paid}
    transcripts = transcribe.run(imported, session_path, paid=paid)
    if gallery is None:
        gallery, owner_subject = owner_gallery(source)
    else:
        gallery, owner_subject = Path(gallery).resolve(strict=True), None
    result['owner_gallery'] = str(gallery)
    result['owner_subject'] = owner_subject or 'account_owner'
    result['transcripts'] = [str(p) for p in transcripts]
    for c in selected:
        result['pipelines'][c] = [str(resolve(imported, t, detector_paths[c], voiced, gallery)) for t in transcripts]
    if len(selected) == 2:
        result['comparisons'] = [str(comparison.run(a, b)) for a, b in zip(
            result['pipelines'][selected[0]], result['pipelines'][selected[1]])]
    store.index(imported, session_path, [p for paths in result['pipelines'].values() for p in paths])
    result['pipeline_version'] = 'v4-ecapa'
    output = runtime() / 'runs' / (digest(result) + '.json')
    write(output, result)
    return {'run_manifest': str(output), **result}


def resolve(imported, transcript, detector, voiced, gallery):
    from . import ecapa_voiceprint, ecapa_resolution
    spatial = attribution_v4.run(attribution_v3.run(imported, transcript, detector, voiced))
    needed = {s['speaker_raw'] for s in read(spatial)['data']['segments']
              if ecapa_resolution.eligible(s) and 'overlapping_segment_timestamp' not in s['flags']}
    voice = ecapa_voiceprint.run(imported, transcript, voiced, gallery, needed)
    return ecapa_resolution.run(spatial, voice)
