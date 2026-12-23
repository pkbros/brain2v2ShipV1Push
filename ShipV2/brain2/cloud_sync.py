"""Best-effort sync between the local runtime dir and a persistent volume.

Cloud Run Gen2 can mount a GCS bucket (e.g. at /mnt/gcs) via
SHIPV1_PERSIST_DIR. SQLite WAL over GCS FUSE is unsafe for live mmap/locking,
so the database is never used in place on the mount: pull copies it into the
local runtime dir at startup, and push writes it back with the SQLite backup
API (a consistent snapshot, no -wal/-shm files involved). Other runtime files
(models, artifacts, calls, ...) are copied atomically (temp file in the
destination dir + os.replace) only when missing or newer on the source side.

Both entry points are no-ops when SHIPV1_PERSIST_DIR is unset, and never raise:
a broken or read-only mount must not break ingest/correction/startup.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

from .config import runtime

_LOCK = threading.RLock()

# Subdirectories synced in both directions (in addition to brain2.db itself).
SUBDIRS = ('models', 'artifacts', 'calls', 'signal_calls', 'ingest_chunks')
_DB_SIDECARS = ('-wal', '-shm', '-journal')


def persist_dir():
    """Configured persistent directory, or None when sync is disabled."""
    from .config import get
    value = get('PERSIST_DIR', '') or os.environ.get('SHIPV1_PERSIST_DIR', '')
    value = (value or '').strip()
    return Path(value) if value else None


def _log(message):
    print(f'[cloud_sync] {message}', file=sys.stderr, flush=True)


def _needs_copy(src, dst):
    try:
        if not dst.exists():
            return True
        src_stat, dst_stat = src.stat(), dst.stat()
        if src_stat.st_size != dst_stat.st_size and src_stat.st_mtime <= dst_stat.st_mtime:
            # Same-or-older mtime but different content: still sync, so a file
            # rewritten within timestamp granularity is not silently skipped.
            if src_stat.st_mtime == dst_stat.st_mtime:
                return True
        return src_stat.st_mtime > dst_stat.st_mtime
    except OSError:
        return True


def _replace(tmp, dst):
    """os.replace with brief retries (transient locks, e.g. Windows AV/indexer)."""
    for attempt in range(10):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.1 * (attempt + 1))


def _atomic_copy(src, dst):
    """Copy src onto dst atomically (same-dir temp file + os.replace)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dst.parent), prefix=dst.name + '.', suffix='.tmp')
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        shutil.copy2(src, tmp)
        _replace(tmp, dst)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return dst


def _copy_tree(src_root, dst_root, stats):
    if not src_root.is_dir():
        return
    for src in sorted(src_root.rglob('*')):
        if not src.is_file():
            continue
        rel = src.relative_to(src_root)
        if _DB_SIDECARS and src.name.endswith(_DB_SIDECARS):
            continue
        if src.suffix == '.tmp':
            continue
        dst = dst_root / rel
        if _needs_copy(src, dst):
            _atomic_copy(src, dst)
            stats['copied'] += 1
        else:
            stats['skipped'] += 1


def _backup_db(src_db, dst_db):
    """Atomically snapshot src_db onto dst_db via the SQLite backup API."""
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dst_db.parent), prefix=dst_db.name + '.', suffix='.tmp')
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink(missing_ok=True)  # sqlite creates it; an empty file is also fine as a target
    try:
        src_conn = sqlite3.connect(str(src_db), timeout=30)
        try:
            dst_conn = sqlite3.connect(str(tmp), timeout=30)
            try:
                with dst_conn:
                    src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        _replace(tmp, dst_db)
        # A consolidated backup must not be paired with stale WAL/SHM files
        # left on the persistent volume by any earlier direct copy.
        for suffix in _DB_SIDECARS:
            Path(str(dst_db) + suffix).unlink(missing_ok=True)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def pull_from_persist():
    """Copy persisted brain2.db + subdirectories into runtime() if newer/missing."""
    persist = persist_dir()
    if persist is None:
        return {'enabled': False, 'copied': 0, 'skipped': 0}
    stats = {'enabled': True, 'persist_dir': str(persist), 'copied': 0, 'skipped': 0}
    with _LOCK:
        try:
            if not persist.is_dir():
                _log(f'persist dir does not exist yet, skipping pull: {persist}')
                return stats
            local = runtime()
            src_db = persist / 'brain2.db'
            dst_db = local / 'brain2.db'
            if src_db.is_file() and _needs_copy(src_db, dst_db):
                _atomic_copy(src_db, dst_db)
                # Never pair a freshly pulled main DB with a stale local WAL.
                for suffix in _DB_SIDECARS:
                    Path(str(dst_db) + suffix).unlink(missing_ok=True)
                for suffix in ('-wal', '-shm'):
                    src_side = Path(str(src_db) + suffix)
                    if src_side.is_file():
                        _atomic_copy(src_side, Path(str(dst_db) + suffix))
                stats['copied'] += 1
            for name in SUBDIRS:
                _copy_tree(persist / name, local / name, stats)
            # Any other top-level persisted files (future-proofing).
            for src in sorted(persist.iterdir()):
                if src.is_file() and src.name != 'brain2.db' and not src.name.endswith(_DB_SIDECARS):
                    dst = local / src.name
                    if _needs_copy(src, dst):
                        _atomic_copy(src, dst)
                        stats['copied'] += 1
        except Exception as e:  # never block startup on sync problems
            _log(f'pull_from_persist failed ({type(e).__name__}: {e}); continuing with local runtime')
            stats['error'] = str(e)
    return stats


def push_to_persist(strict=False):
    """Back up brain2.db and copy runtime() files back to the persistent dir.

    When strict=True, sync failures raise instead of being swallowed so an HTTP
    ingest handler can return 5xx and make the phone keep/retry its local chunk.
    """
    persist = persist_dir()
    if persist is None:
        return {'enabled': False, 'copied': 0, 'skipped': 0}
    stats = {'enabled': True, 'persist_dir': str(persist), 'copied': 0, 'skipped': 0}
    with _LOCK:
        try:
            local = runtime()
            persist.mkdir(parents=True, exist_ok=True)
            src_db = local / 'brain2.db'
            if src_db.is_file():
                # Always take a fresh backup snapshot after a write: the backup
                # is a consistent committed view even if mtimes tie.
                _backup_db(src_db, persist / 'brain2.db')
                stats['copied'] += 1
            for name in SUBDIRS:
                _copy_tree(local / name, persist / name, stats)
            for src in sorted(local.iterdir()):
                if src.is_file() and src.name != 'brain2.db' and not src.name.endswith(_DB_SIDECARS):
                    dst = persist / src.name
                    if _needs_copy(src, dst):
                        _atomic_copy(src, dst)
                        stats['copied'] += 1
                    else:
                        stats['skipped'] += 1
        except Exception as e:  # never block a completed write on sync problems
            _log(f'push_to_persist failed ({type(e).__name__}: {e})')
            stats['error'] = str(e)
            if strict:
                raise
    return stats
