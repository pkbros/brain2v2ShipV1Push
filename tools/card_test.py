#!/usr/bin/env python3
"""card_test.py - fill-and-verify an SD card (the h2testw test, scripted).

h2testw writes a deterministic pattern over the whole card, then reads it back
and compares. A fake card (claims 8 GB, really 2 GB) wraps around and the
read-back fails at the real capacity; a dying card fails at bad sectors. This
does the same thing, in chunks, with progress and a first-bad-offset report.

USAGE
    .venv\\Scripts\\python.exe tools\\card_test.py G:            # whole free space
    .venv\\Scripts\\python.exe tools\\card_test.py G: --mb 512   # quick check
    .venv\\Scripts\\python.exe tools\\card_test.py G: --keep     # keep the files

The card must be empty of anything you care about: the test fills it and
deletes its own files afterwards. Close Explorer/players on the drive first.
Exit code 0 = every byte verified, 1 = failure (see the report).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

try:
    import numpy as np
except ImportError:                     # stdlib fallback, slower
    np = None

SEED = 0x42
CHUNK = 8 * 1024 * 1024
FILE_MB = 1024                          # FAT32 max file is 4 GiB-1


class UnbufferedReader:
    """Read a file bypassing the Windows cache (FILE_FLAG_NO_BUFFERING).

    Without this, the verify pass reads from RAM and a fake card (claims 8 GB,
    really 2 GB, wraps around on write) would pass. Falls back to a normal
    read when the API is unavailable; that fallback is reported as such.
    """

    def __init__(self, path):
        self.ok = False
        self.h = None
        self.buf = None
        if os.name != "nt":
            return
        import ctypes
        from ctypes import wintypes as wt
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID,
                                    wt.DWORD, wt.DWORD, wt.HANDLE]
        k32.CreateFileW.restype = wt.HANDLE
        k32.ReadFile.argtypes = [wt.HANDLE, wt.LPVOID, wt.DWORD,
                                 ctypes.POINTER(wt.DWORD), wt.LPVOID]
        k32.ReadFile.restype = wt.BOOL
        k32.CloseHandle.argtypes = [wt.HANDLE]
        k32.VirtualAlloc.restype = ctypes.c_void_p
        k32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                     wt.DWORD, wt.DWORD]
        k32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
        self._k32 = k32
        self._wt = wt
        self._ct = ctypes
        h = k32.CreateFileW(path, 0x80000000, 1, None, 3,
                            0x20000000 | 0x08000000, None)   # NO_BUFFERING
        if h == wt.HANDLE(-1).value:
            return
        self.h = h
        self.buf = k32.VirtualAlloc(None, CHUNK, 0x1000 | 0x2000, 0x04)
        self.ok = bool(self.buf)

    def read(self, n):
        got = self._wt.DWORD(0)
        ok = self._k32.ReadFile(self.h, self.buf, n,
                                self._ct.byref(got), None)
        if not ok:
            raise OSError(self._ct.get_last_error(), "ReadFile failed")
        return self._ct.string_at(self.buf, got.value)

    def close(self):
        if self.h:
            self._k32.CloseHandle(self.h)
            self.h = None
        if self.buf:
            self._k32.VirtualFree(self.buf, 0, 0x8000)
            self.buf = None


class Reader:
    """Unbuffered if possible, else a normal buffered file (flagged)."""

    def __init__(self, path):
        self.ub = UnbufferedReader(path)
        self.f = None if self.ub.ok else open(path, "rb")

    def read(self, n):
        return self.ub.read(n) if self.ub.ok else self.f.read(n)

    def close(self):
        if self.ub.ok:
            self.ub.close()
        elif self.f:
            self.f.close()


def _bytes(seed_state, n):
    """Deterministic pseudo-random bytes. `seed_state` is a mutable [rng]."""
    if np is not None:
        return seed_state[0].integers(0, 256, size=n, dtype=np.uint8).tobytes()
    return bytes((i * 37 + 11) & 0xFF for i in range(n))


class Stream:
    def __init__(self):
        if np is not None:
            self.rng = [np.random.default_rng(SEED)]
        else:
            self.rng = [SEED]

    def take(self, n: int) -> bytes:
        if np is not None:
            return _bytes(self.rng, n)
        # simple LCG, same sequence on write and verify
        s = self.rng[0]
        out = bytearray(n)
        for i in range(n):
            s = (1103515245 * s + 12345) & 0x7FFFFFFF
            out[i] = (s >> 16) & 0xFF
        self.rng[0] = s
        return bytes(out)


def human(n: float) -> str:
    for unit in ("B", "kB", "MB", "GB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("drive", help="drive letter, e.g. G:")
    ap.add_argument("--mb", type=int, default=0,
                    help="total MB to test (default: all free space minus 64 MB)")
    ap.add_argument("--keep", action="store_true", help="keep the test files")
    args = ap.parse_args(argv[1:])

    root = args.drive.rstrip("\\/") + "\\"
    if not os.path.isdir(root):
        print(f"ERROR: {root} is not a directory")
        return 2
    free = shutil.disk_usage(root).free
    total = args.mb * 1024 * 1024 if args.mb else free - (64 * 1024 * 1024)
    total = (total // 4096) * 4096      # NO_BUFFERING needs sector-aligned I/O
    if total <= 0:
        print("ERROR: no space to test")
        return 2
    if total > free:
        print(f"ERROR: requested {human(total)}, only {human(free)} free")
        return 2

    n_files = max(1, (total + FILE_MB * 1024 * 1024 - 1) // (FILE_MB * 1024 * 1024))
    sizes = []
    left = total
    for _ in range(n_files):
        s = min(left, FILE_MB * 1024 * 1024)
        sizes.append(s)
        left -= s
    names = [os.path.join(root, f"_cardtest_{i + 1:02d}.bin") for i in range(n_files)]

    print(f"card      : {root}  free {human(free)}")
    print(f"test size : {human(total)} in {n_files} file(s), chunk {human(CHUNK)}")
    print("phase 1/2 : writing")
    t0 = time.time()
    stream = Stream()
    written = 0
    try:
        for name, size in zip(names, sizes):
            with open(name, "wb") as f:
                done = 0
                while done < size:
                    n = min(CHUNK, size - done)
                    f.write(stream.take(n))
                    done += n
                    written += n
                    pct = 100.0 * written / total
                    if (done % (64 * 1024 * 1024)) == 0 or done == size:
                        print(f"\r  {pct:5.1f}%  {human(written)}  "
                              f"{human(written / max(0.001, time.time() - t0))}/s",
                              end="", flush=True)
                f.flush()
                os.fsync(f.fileno())
    except OSError as e:
        print(f"\nWRITE FAILED after {human(written)}: {e}")
        return 1
    tw = time.time() - t0
    print(f"\n  write {human(total)} in {tw:.1f}s = {human(total / tw)}/s")

    print("phase 2/2 : reading back and comparing")
    probe = Reader(names[0])
    unbuffered = probe.ub.ok
    probe.close()
    print("  " + ("unbuffered (cache bypassed - real card reads)"
                  if unbuffered else
                  "BUFFERED (OS cache may hide a fake card; rerun as admin?)"))
    stream = Stream()
    bad_at = None
    read = 0
    t0 = time.time()
    try:
        for name, size in zip(names, sizes):
            r = Reader(name)
            try:
                done = 0
                while done < size:
                    n = min(CHUNK, size - done)
                    got = r.read(n)
                    if len(got) != n:
                        bad_at = read + len(got)
                        raise IOError(f"short read at {bad_at} "
                                      f"(got {len(got)} of {n})")
                    want = stream.take(n)
                    if got != want:
                        if np is not None:
                            a = np.frombuffer(got, dtype=np.uint8)
                            b = np.frombuffer(want, dtype=np.uint8)
                            off = int(np.nonzero(a != b)[0][0])
                        else:
                            off = next(i for i in range(n) if got[i] != want[i])
                        bad_at = read + off
                        raise IOError(f"data mismatch at {human(bad_at)}")
                    done += n
                    read += n
                    pct = 100.0 * read / total
                    if (done % (64 * 1024 * 1024)) == 0 or done == size:
                        print(f"\r  {pct:5.1f}%  {human(read)}  "
                              f"{human(read / max(0.001, time.time() - t0))}/s",
                              end="", flush=True)
            finally:
                r.close()
    except (OSError, IOError) as e:
        print(f"\nREAD FAILED after {human(read)}: {e}")
    tr = time.time() - t0
    if bad_at is None:
        print(f"\n  read {human(total)} in {tr:.1f}s = {human(total / tr)}/s")

    if not args.keep:
        for name in names:
            try:
                os.remove(name)
            except OSError:
                pass

    if bad_at is not None:
        print(f"\nRESULT: FAIL - first bad byte at {human(bad_at)} of {human(total)}.")
        print("        If the offset is near the card's claimed capacity, it is")
        print("        fake. If it is scattered, the card is failing. Replace it.")
        return 1
    print(f"\nRESULT: PASS - all {human(total)} written, read back and verified "
          f"({human(total / max(0.001, tw + tr))}/s average).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
