"""Brain2 v2 — WAV header repair (PC side, stdlib only).

In-place header rewrites (seek+write) are unreliable on the ESP32 SD stack:
a file can hold N seconds of valid audio while its header claims M << N,
and players stop at M ("53-second" file that is really 4+ minutes).
This script trusts the CARD (actual bytes) and the sidecar, not the header:

    .venv\\Scripts\\python.exe tools\\fix_wav.py G:\\REC_0002_3169.wav

- data length = sidecar "bytes" if present and sane, else size-44
- truncates stray appended bytes (checkpoint patches that landed at EOF)
- rewrites flen/datalen, prints before/after durations
"""

import json
import struct
import sys
from pathlib import Path

RATE_DATA = 32000  # 16 kHz 16-bit mono


def main():
    if len(sys.argv) < 2:
        print("usage: fix_wav.py <file.wav>")
        sys.exit(1)
    p = Path(sys.argv[1])
    raw = p.read_bytes()
    if raw[0:4] != b"RIFF" or raw[8:12] != b"WAVE":
        print("not a WAV file, refusing")
        sys.exit(2)
    h_flen, h_data = struct.unpack_from("<I", raw, 4)[0], struct.unpack_from("<I", raw, 40)[0]
    size_data = len(raw) - 44
    print(f"header claims: {h_data / RATE_DATA:.1f}s | on card: {size_data / RATE_DATA:.1f}s")

    data_len = size_data
    sp = p.with_suffix(".json")
    if sp.exists():
        try:
            sc = json.loads(sp.read_text())
            b = int(sc.get("bytes", 0))
            if 0 < b <= size_data:
                data_len = b
                print(f"sidecar says:  {b / RATE_DATA:.1f}s -> truncating stray tail")
        except (ValueError, KeyError):
            pass

    fixed = bytearray(raw[: 44 + data_len])
    struct.pack_into("<I", fixed, 4, 36 + data_len)
    struct.pack_into("<I", fixed, 40, data_len)
    p.write_bytes(fixed)
    print(f"repaired: header = {data_len / RATE_DATA:.1f}s, file = {len(fixed)} bytes")


if __name__ == "__main__":
    main()
