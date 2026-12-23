"""Brain2 v2 — Stage C upload receiver (laptop side, stdlib only).

Run on the laptop (same WiFi as the pendant), or expose via ngrok for
pendant-direct uploads from anywhere:

    .venv\\Scripts\\python.exe tools\\recv_server.py [--port 8000] [--outdir uploads]
    ngrok http 8000   # then set SERVER_URL to https://<id>.ngrok.io/upload

The pendant POSTs each closed WAV as raw octet-stream with an X-Filename
header. Files land in uploads/ (created next to the repo root... resolved
from this script's location, like the logger). Server prints size per file.
POST /hello is the stress_rec radio probe (logged, never stored).
GET / shows a one-line status + file count.
"""

import argparse
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OUTDIR = Path(__file__).resolve().parent.parent / "uploads"

HELLOS = []  # hello probe log (in-memory): radio-path evidence per session


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # keep console clean; we print our own lines

    def do_GET(self):
        files = sorted(OUTDIR.glob("*.wav")) if OUTDIR.exists() else []
        lines = [f"brain2v2 receiver: {len(files)} file(s) in {OUTDIR}",
                 f"hellos: {len(HELLOS)}"]
        lines += HELLOS[-10:]
        body = ("\n".join(lines) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/hello":
            # stress_rec radio-path probe: small JSON, logged, never stored.
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            line = f"hello {body.decode('utf-8', 'replace')}"
            print(line)
            HELLOS.append(line)
            self.send_response(200)
            self.end_headers()
            return
        if self.path != "/upload":
            self.send_response(404)
            self.end_headers()
            return
        name = "".join(c if (c.isalnum() or c in "-_.") else "_"
                        for c in self.headers.get("X-Filename", "upload.wav"))
        # v1 assumed wav-only and forced a .wav tail (v2 uploads sidecars too:
        # REC_*.json arrived as REC_*.json.wav — field 2026-10-10). Keep the
        # sender's extension; default .wav only when there is none.
        if not (name.lower().endswith(".wav") or name.lower().endswith(".json")):
            name += ".wav"
        length = int(self.headers.get("Content-Length", 0))
        OUTDIR.mkdir(parents=True, exist_ok=True)
        path = OUTDIR / name
        # Field lesson 2026-10-10: a halted pendant holds its socket open
        # mid-POST forever. Timeout + threads so one stuck client can never
        # wedge the server (and ngrok health checks) again.
        self.connection.settimeout(120)
        print(f"incoming {name} ({length} bytes)...", flush=True)
        received = 0
        try:
            with open(path, "wb") as f:
                while received < length:
                    chunk = self.rfile.read(min(65536, length - received))
                    if not chunk:
                        break
                    f.write(chunk)
                    received += len(chunk)
        except (ConnectionError, socket.timeout, BrokenPipeError) as e:
            print(f"DROPPED {name} at {received}/{length} ({e}) — client gone, still alive")
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return
        ok = received == length
        print(f"{'saved' if ok else 'SHORT'} {path} ({received}/{length} bytes)")
        self.send_response(200 if ok else 500)
        self.end_headers()


def main():
    ap = argparse.ArgumentParser(description="Receive pendant WAV uploads.")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--outdir", default=None)
    args = ap.parse_args()
    global OUTDIR
    if args.outdir:
        OUTDIR = Path(args.outdir)
    OUTDIR.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"listening on port {args.port}, saving to {OUTDIR} (Ctrl+C stops)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
