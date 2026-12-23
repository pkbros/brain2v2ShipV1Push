"""V2 Orchestrator: Single unified blended spatial + joint session-cluster ECAPA pipeline."""
from pathlib import Path
from . import audio, speech, sessions, detectors, transcribe, attribution_v3, attribution_v4, store
from .detectors import ARMS, CANDIDATE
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


def run(source, bundle, candidate=CANDIDATE, paid=False, wall_start_ms=None, gallery=None):
    selected = ARMS if candidate in ('both', CANDIDATE) else (candidate,)
    imported = audio.import_recording(source, wall_start_ms=wall_start_ms)
    voiced = speech.run(imported)
    session_path = sessions.run(voiced)
    detector_paths = {c: detectors.run(imported, bundle, c) for c in selected}
    result = {
        'schema_version': 2,
        'import': str(imported),
        'speech': str(voiced),
        'sessions': str(session_path),
        'detectors': {c: str(p) for c, p in detector_paths.items()},
        'transcripts': [],
        'pipelines': {},
        'comparisons': [],
        'paid_enabled': paid,
    }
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
    store.index(imported, session_path, [p for paths in result['pipelines'].values() for p in paths])
    result['pipeline_version'] = 'v2-blended-joint-cluster'
    output = runtime() / 'runs' / (digest(result) + '.json')
    write(output, result)
    return {'run_manifest': str(output), **result}


def resolve(imported, transcript, detector, voiced, gallery):
    from . import ecapa_voiceprint, ecapa_resolution
    spatial = attribution_v4.run(attribution_v3.run(imported, transcript, detector, voiced))
    # Pool all non-noise diarization clusters so Single-Wearer + Split-Cluster Merge
    # can compare every cluster in the session against the owner registration.
    voice = ecapa_voiceprint.run(imported, transcript, voiced, gallery, None)
    return ecapa_resolution.run(spatial, voice)
