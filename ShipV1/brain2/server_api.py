"""Lightweight local HTTP server for companion app ingestion and review control.

Standard library only: zero external web framework dependencies.
Endpoints:
  GET  /api/v1/status           - Database, review queue and memory status counts
  GET  /api/v1/review-queue     - Unresolved turns with provenance and candidate views
  POST /api/v1/correct          - Apply human correction overlay
  GET  /api/v1/clip/<segment_id>- Dynamic trimmed playable WAV clip (or JSON metadata)
  POST /api/v1/ingest-chunk     - Ingest recording chunk with phone wall-clock time
"""
import base64
import http.server
import json
import re
import urllib.parse
from pathlib import Path
from .config import runtime
from .artifacts import sha_file
from . import store
from .mcp_server import CANDIDATES


def parse_query(url_str):
    parsed = urllib.parse.urlparse(url_str)
    qs = urllib.parse.parse_qs(parsed.query)
    params = {}
    for k, v in qs.items():
        params[k] = v[0] if len(v) == 1 else v
    return parsed.path, params


def parse_multipart(body, boundary):
    delimiter = b'--' + boundary
    parts = body.split(delimiter)
    fields = {}
    files = {}
    for part in parts:
        # Strip only the leading CRLF/LF after the boundary delimiter; NEVER .strip()
        # the whole part, or binary WAV payloads ending in 0x20/0x09/0x0a/0x0d lose bytes!
        if part.startswith(b'\r\n'):
            part = part[2:]
        elif part.startswith(b'\n'):
            part = part[1:]
        if not part or part.startswith(b'--'):
            continue
        if b'\r\n\r\n' in part:
            header_bytes, payload = part.split(b'\r\n\r\n', 1)
        elif b'\n\n' in part:
            header_bytes, payload = part.split(b'\n\n', 1)
        else:
            continue
        if payload.endswith(b'\r\n'):
            payload = payload[:-2]
        elif payload.endswith(b'\n'):
            payload = payload[:-1]
        headers = header_bytes.decode('utf-8', errors='replace')
        name_match = re.search(r'name="([^"]+)"', headers)
        filename_match = re.search(r'filename="([^"]+)"', headers)
        if name_match:
            name = name_match.group(1)
            if filename_match:
                files[name] = {'filename': filename_match.group(1), 'data': payload}
            else:
                fields[name] = payload.decode('utf-8', errors='replace')
    return fields, files


class Brain2RequestHandler(http.server.BaseHTTPRequestHandler):
    server_version = 'Brain2Server/0.5.0'

    def log_message(self, format, *args):
        # Keep test runs clean; suppress default stdio request logging
        pass

    def send_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Accept')

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def send_json(self, status_code, data):
        encoded = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(encoded)

    def send_error_json(self, status_code, message):
        self.send_json(status_code, {'error': message, 'status': status_code})

    def do_GET(self):
        path, params = parse_query(self.path)
        try:
            if path == '/api/v1/status':
                self.handle_get_status()
            elif path == '/api/v1/review-queue':
                self.handle_get_review_queue(params)
            elif path.startswith('/api/v1/clip/'):
                segment_id = path[len('/api/v1/clip/'):]
                self.handle_get_clip(segment_id, params)
            else:
                self.send_error_json(404, f'Unknown endpoint: {path}')
        except ValueError as e:
            self.send_error_json(400, str(e))
        except Exception as e:
            self.send_error_json(500, f'Internal error: {e}')

    def do_POST(self):
        path, params = parse_query(self.path)
        content_len = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_len) if content_len > 0 else b''
        content_type = self.headers.get('Content-Type', '')
        try:
            if path == '/api/v1/correct':
                self.handle_post_correct(body, content_type)
            elif path == '/api/v1/ingest-chunk':
                self.handle_post_ingest_chunk(body, content_type)
            elif path == '/api/v1/research-chunk':
                self.handle_post_research_chunk(body, content_type)
            else:
                self.send_error_json(404, f'Unknown endpoint: {path}')
        except ValueError as e:
            self.send_error_json(400, str(e))
        except Exception as e:
            self.send_error_json(500, f'Internal error: {e}')

    def handle_get_status(self):
        status_data = store.status()
        self.send_json(200, {'ok': True, **status_data})

    def handle_get_review_queue(self, params):
        candidate = params.get('candidate', 'both')
        if candidate not in ('both', 'A', 'B', CANDIDATES[1], CANDIDATES[2]):
            raise ValueError("Candidate must be 'both', 'A', or 'B'")
        cand_arg = CANDIDATES[1] if candidate == 'A' else (CANDIDATES[2] if candidate == 'B' else candidate)
        limit = int(params.get('limit', 20))
        offset = int(params.get('offset', 0))
        grouped = params.get('grouped', 'false').lower() in ('1', 'true', 'yes')
        recording_id = params.get('recording_id')
        session_id = params.get('session_id')
        result = store.list_review(candidate=cand_arg, recording_id=recording_id,
                                   session_id=session_id, limit=limit, offset=offset, grouped=grouped)
        self.send_json(200, {'ok': True, **result})

    def handle_get_clip(self, segment_id, params):
        if not segment_id:
            raise ValueError('Missing segment_id')
        meta = store.clip(segment_id)
        wants_json = (params.get('format') == 'json' or
                      self.headers.get('Accept', '') == 'application/json')
        if wants_json:
            self.send_json(200, {'ok': True, **meta})
            return
        if not meta.get('available'):
            self.send_error_json(404, f"Original audio source for segment '{segment_id}' is not available on disk")
            return
        source_path = meta.get('source_path')
        if not source_path or not Path(source_path).exists():
            source_uri = meta.get('source_uri', '')
            if source_uri.startswith('file:///'):
                raw = urllib.parse.unquote(source_uri[8:])
                if re.match(r'^[a-zA-Z]:', raw):
                    source_path = raw
                elif re.match(r'^/[a-zA-Z]:', raw):
                    source_path = raw[1:]
                else:
                    source_path = raw
        spans = meta['source_spans']
        from . import audio
        wav_bytes = audio.extract_spans_wav(source_path, spans)
        self.send_response(200)
        self.send_header('Content-Type', 'audio/wav')
        self.send_header('Content-Length', str(len(wav_bytes)))
        self.send_header('X-Segment-Id', segment_id)
        self.send_header('X-Duration-Ms', str(meta.get('duration_ms', 0)))
        self.send_header('X-Spans-Count', str(len(spans)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(wav_bytes)

    def handle_post_correct(self, body, content_type):
        if 'application/json' not in content_type:
            raise ValueError('Content-Type must be application/json')
        data = json.loads(body.decode('utf-8'))
        segment_id = data.get('segment_id')
        if not segment_id:
            raise ValueError('Missing segment_id')
        candidate = data.get('candidate', 'both')
        candidate_map = {'A': CANDIDATES[1], 'B': CANDIDATES[2], 'both': '*'}
        if candidate not in candidate_map:
            raise ValueError("Candidate must be 'A', 'B', or 'both'")
        target = candidate_map[candidate]
        patch = {}
        if 'label' in data:
            patch['owner_label'] = data['label']
        if 'status' in data:
            patch['status'] = data['status']
        if 'text' in data:
            patch['text'] = data['text']
        if 'patch' in data and isinstance(data['patch'], dict):
            patch.update(data['patch'])
        if not patch:
            raise ValueError('No valid patch fields provided (label, status, text)')
        store.correction(segment_id, patch, target)
        self.send_json(200, {'ok': True, 'segment_id': segment_id, 'candidate': candidate, 'applied_patch': patch})

    def _save_research_payload(self, wav_data, csv_data, raw_subject, raw_mode, wall_start_ms, orig_name):
        import hashlib
        import time
        from .config import ROOT
        from .research import parse_research_filename

        safe_name = Path(orig_name).name if orig_name else f'REC_{int(time.time() * 1000)}.wav'
        safe_name = re.sub(r'[^A-Za-z0-9._-]', '_', safe_name)
        if not safe_name.lower().endswith('.wav'):
            safe_name += '.wav'

        # Trust the pendant's filename tag over phone .meta whenever present
        fn_subj, fn_mode = parse_research_filename(safe_name)
        subject = fn_subj or re.sub(r'[^A-Za-z0-9_-]', '_', (raw_subject or 'unknown').strip()) or 'unknown'
        mode = fn_mode or re.sub(r'[^A-Za-z0-9_-]', '_', (raw_mode or 'test').strip()) or 'test'

        out_dir = ROOT / 'research_data' / subject / mode
        out_dir.mkdir(parents=True, exist_ok=True)
        out_wav = out_dir / safe_name

        # Never overwrite a different recording that happens to share the same filename
        if out_wav.exists() and out_wav.read_bytes() != wav_data:
            short_hash = hashlib.sha256(wav_data).hexdigest()[:8]
            stem = safe_name[:-4]
            safe_name = f'{stem}_{short_hash}.wav'
            out_wav = out_dir / safe_name

        out_wav.write_bytes(wav_data)
        if csv_data:
            out_wav.with_suffix('.csv').write_bytes(csv_data)

        meta = {
            'subject': subject,
            'mode': mode,
            'wall_start_ms': wall_start_ms,
            'filename': safe_name,
            'bytes': len(wav_data),
            'sha256': hashlib.sha256(wav_data).hexdigest(),
            'received_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        }
        out_wav.with_suffix('.meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
        return {'ok': True, 'status': 'saved', 'subject': subject, 'mode': mode,
                'filename': safe_name, 'bytes': len(wav_data)}

    def handle_post_research_chunk(self, body, content_type):
        if 'multipart/form-data' not in content_type:
            raise ValueError('Expected multipart/form-data')
        match = re.search(r'boundary=([^\s;]+)', content_type)
        if not match:
            raise ValueError('Missing boundary in multipart/form-data')
        boundary = match.group(1).encode('utf-8')
        fields, files = parse_multipart(body, boundary)
        if 'wav' not in files or not files['wav']['data']:
            raise ValueError("Missing 'wav' audio file payload")
        wav_data = files['wav']['data']
        csv_data = files['csv']['data'] if 'csv' in files else None

        wall_start_ms = None
        if fields.get('wall_start_ms', '').strip():
            wall_start_ms = int(fields['wall_start_ms'].strip())

        orig_name = (fields.get('filename') or files['wav'].get('filename') or '').strip()
        res = self._save_research_payload(
            wav_data, csv_data,
            fields.get('subject'), fields.get('mode'),
            wall_start_ms, orig_name,
        )
        self.send_json(200, res)

    def handle_post_ingest_chunk(self, body, content_type):
        wav_data = None
        csv_data = None
        wall_start_ms = None
        candidate = 'both'
        paid = False
        orig_name = ''

        if 'multipart/form-data' in content_type:
            match = re.search(r'boundary=([^\s;]+)', content_type)
            if not match:
                raise ValueError('Missing boundary in multipart/form-data')
            boundary = match.group(1).encode('utf-8')
            fields, files = parse_multipart(body, boundary)
            if 'wav' in files:
                wav_data = files['wav']['data']
                orig_name = (fields.get('filename') or files['wav'].get('filename') or '').strip()
            if 'csv' in files:
                csv_data = files['csv']['data']
            elif 'csv' in fields:
                csv_data = fields['csv'].encode('utf-8')
            if 'wall_start_ms' in fields and fields['wall_start_ms'].strip():
                wall_start_ms = int(fields['wall_start_ms'].strip())
            if 'candidate' in fields:
                candidate = fields['candidate'].strip()
            if 'paid' in fields:
                paid = fields['paid'].lower() in ('1', 'true', 'yes')
        elif 'application/json' in content_type:
            data = json.loads(body.decode('utf-8'))
            if 'wav_base64' in data:
                wav_data = base64.b64decode(data['wav_base64'])
                orig_name = (data.get('filename') or '').strip()
            elif 'wav_path' in data:
                wav_path = Path(data['wav_path']).resolve(strict=True)
                wav_data = wav_path.read_bytes()
                orig_name = wav_path.name
                sibling_csv = wav_path.with_suffix('.csv')
                if sibling_csv.exists() and 'csv_text' not in data and 'csv_path' not in data:
                    csv_data = sibling_csv.read_bytes()
            if 'csv_text' in data:
                csv_data = data['csv_text'].encode('utf-8')
            elif 'csv_path' in data:
                csv_data = Path(data['csv_path']).resolve(strict=True).read_bytes()
            if 'wall_start_ms' in data and data['wall_start_ms'] is not None:
                wall_start_ms = int(data['wall_start_ms'])
            if 'candidate' in data:
                candidate = data['candidate']
            if 'paid' in data:
                paid = bool(data['paid'])
        else:
            raise ValueError('Expected multipart/form-data or application/json')

        if not wav_data:
            raise ValueError("Missing 'wav' audio file payload")

        # Safety net: if a research-tagged recording hits /api/v1/ingest-chunk, redirect it to
        # research_data/<subject>/<mode>/ so it never touches brain2.db or triggers paid Gemini.
        from .research import parse_research_filename
        fn_subj, fn_mode = parse_research_filename(orig_name)
        if fn_subj:
            res = self._save_research_payload(wav_data, csv_data, fn_subj, fn_mode, wall_start_ms, orig_name)
            self.send_json(200, res)
            return

        # Auto-repair BLE-streamed WAV header & align CSV in staging so BLE packet drops never fail ingest
        wav_data, csv_data = repair_ble_chunk(wav_data, csv_data)

        import hashlib
        wav_hash = hashlib.sha256(wav_data).hexdigest()
        staging_dir = runtime() / 'ingest_chunks' / wav_hash
        staging_dir.mkdir(parents=True, exist_ok=True)
        wav_file = staging_dir / f'REC_{wav_hash[:12]}.wav'
        if not wav_file.exists():
            wav_file.write_bytes(wav_data)
        csv_file = None
        if csv_data:
            csv_file = staging_dir / f'REC_{wav_hash[:12]}.csv'
            csv_file.write_bytes(csv_data)

        from . import ingest
        cand_arg = CANDIDATES[1] if candidate == 'A' else (CANDIDATES[2] if candidate == 'B' else candidate)
        async_mode = False
        if 'multipart/form-data' in content_type and fields.get('async', '').lower() in ('1', 'true', 'yes'):
            async_mode = True
        elif 'application/json' in content_type and data.get('async'):
            async_mode = True

        if async_mode:
            enqueue_background_ingest(wav_file, csv_file, cand_arg, paid, wall_start_ms)
            self.send_json(200, {
                'ok': True,
                'status': 'queued_for_processing',
                'recording_id': wav_hash[:20],
                'wall_start_ms': wall_start_ms
            })
        else:
            res = ingest.ingest_file(wav_file, csv=csv_file, candidate=cand_arg, paid=paid, wall_start_ms=wall_start_ms)
            self.send_json(200, {'ok': True, 'wall_start_ms': wall_start_ms, **res})


import queue
import threading

_INGEST_QUEUE = queue.Queue()
_INGEST_WORKER_STARTED = False
_INGEST_LOCK = threading.Lock()


def _ingest_worker_loop():
    from . import ingest
    while True:
        job = _INGEST_QUEUE.get()
        try:
            wav_file, csv_file, cand_arg, paid, wall_start_ms = job
            ingest.ingest_file(wav_file, csv=csv_file, candidate=cand_arg, paid=paid, wall_start_ms=wall_start_ms)
        except Exception as e:
            print(f'[Brain2 Async Ingest Error] {wav_file}: {e}', flush=True)
        finally:
            _INGEST_QUEUE.task_done()


def enqueue_background_ingest(wav_file, csv_file, cand_arg, paid, wall_start_ms):
    global _INGEST_WORKER_STARTED
    with _INGEST_LOCK:
        if not _INGEST_WORKER_STARTED:
            t = threading.Thread(target=_INGEST_worker_trampoline, daemon=True, name='Brain2AsyncIngest')
            t.start()
            _INGEST_WORKER_STARTED = True
    _INGEST_QUEUE.put((wav_file, csv_file, cand_arg, paid, wall_start_ms))


def _INGEST_worker_trampoline():
    _ingest_worker_loop()


def repair_ble_chunk(wav_data, csv_data=None):
    """Repair truncated/unpatched WAV headers from BLE streaming and align CSV telemetry."""
    import struct
    if len(wav_data) <= 44 or wav_data[:4] != b'RIFF' or wav_data[8:12] != b'WAVE':
        return wav_data, csv_data
    pcm_len = ((len(wav_data) - 44) // 4) * 4  # align to 4-byte 48kHz stereo frame
    if pcm_len < 2400 * 4:
        return wav_data, csv_data
    repaired = bytearray(wav_data[:44 + pcm_len])
    struct.pack_into('<I', repaired, 4, 36 + pcm_len)
    struct.pack_into('<I', repaired, 40, pcm_len)
    wav_out = bytes(repaired)

    # Check if CSV matches the repaired WAV sample count; if BLE dropped packets, omit mismatched CSV
    # so audio.import_recording uses the WAV directly instead of throwing a telemetry count error.
    if csv_data:
        try:
            from . import audio
            samples = pcm_len // 4
            ends = []
            for line in csv_data.decode('utf-8-sig', errors='replace').splitlines():
                if line.startswith('F,'):
                    c = line.split(',')
                    if len(c) < 12 or int(c[11]) != 0:
                        return wav_out, None
                    ends.append(int(c[10]))
            expected = [50 * (i + 1) for i in range(samples // 2400)]
            partial_tail = bool(samples % 2400 and ends == expected + [50 * (len(expected) + 1)])
            if ends != expected and not partial_tail:
                return wav_out, None
        except Exception:
            return wav_out, None
    return wav_out, csv_data


def create_server(host='127.0.0.1', port=8765):
    server = http.server.ThreadingHTTPServer((host, port), Brain2RequestHandler)
    return server


def serve(host='127.0.0.1', port=8765):
    server = create_server(host, port)
    print(f'Brain2 HTTP server listening on http://{host}:{port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
