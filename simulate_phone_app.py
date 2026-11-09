"""Python Android-relay simulator for Brain2 HTTP API.

Simulates the companion mobile app:
- Checks server health and review status
- Uploads audio chunks with phone wall-clock timestamps (enabling 'Tuesday at 11 AM' / 'recently')
- Inspects unresolved review queue turns
- Streams/downloads trimmed playable WAV audio clips
- Submits human corrections (label, status, transcript)
"""
import argparse
import base64
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

# Do not generate pyc files
sys.dont_write_bytecode = True


class PhoneClient:
    def __init__(self, base_url='http://127.0.0.1:8765', timeout=30):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout

    def _request(self, method, endpoint, body=None, headers=None):
        url = f'{self.base_url}{endpoint}'
        req_headers = headers or {}
        data = None
        if body is not None:
            if isinstance(body, (bytes, bytearray)):
                data = body
            elif isinstance(body, dict):
                data = json.dumps(body).encode('utf-8')
                req_headers.setdefault('Content-Type', 'application/json')
            elif isinstance(body, str):
                data = body.encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status = resp.status
                resp_headers = dict(resp.headers)
                resp_data = resp.read()
                content_type = resp_headers.get('Content-Type', '')
                if 'application/json' in content_type:
                    return status, json.loads(resp_data.decode('utf-8')), resp_headers
                return status, resp_data, resp_headers
        except urllib.error.HTTPError as e:
            err_body = e.read()
            try:
                err_json = json.loads(err_body.decode('utf-8'))
                return e.code, err_json, dict(e.headers)
            except Exception:
                return e.code, {'error': err_body.decode('utf-8', errors='replace')}, dict(e.headers)

    def get_status(self):
        status, data, _ = self._request('GET', '/api/v1/status')
        if status != 200:
            raise RuntimeError(f'get_status failed ({status}): {data}')
        return data

    def get_review_queue(self, candidate='both', limit=20, offset=0, grouped=True):
        qs = urllib.parse.urlencode({
            'candidate': candidate, 'limit': limit,
            'offset': offset, 'grouped': 'true' if grouped else 'false'
        })
        status, data, _ = self._request('GET', f'/api/v1/review-queue?{qs}')
        if status != 200:
            raise RuntimeError(f'get_review_queue failed ({status}): {data}')
        return data

    def get_clip_metadata(self, segment_id):
        status, data, _ = self._request('GET', f'/api/v1/clip/{segment_id}?format=json')
        if status != 200:
            raise RuntimeError(f'get_clip_metadata failed ({status}): {data}')
        return data

    def download_clip_wav(self, segment_id):
        status, data, headers = self._request('GET', f'/api/v1/clip/{segment_id}')
        if status != 200:
            raise RuntimeError(f'download_clip_wav failed ({status}): {data}')
        return data, headers

    def correct_turn(self, segment_id, candidate='both', label=None, status=None, text=None):
        payload = {'segment_id': segment_id, 'candidate': candidate}
        if label:
            payload['label'] = label
        if status:
            payload['status'] = status
        if text:
            payload['text'] = text
        http_status, data, _ = self._request('POST', '/api/v1/correct', body=payload)
        if http_status != 200:
            raise RuntimeError(f'correct_turn failed ({http_status}): {data}')
        return data

    def upload_chunk(self, wav_path, csv_path=None, wall_start_ms=None, candidate='both', paid=False):
        wav_path = Path(wav_path).resolve(strict=True)
        if wall_start_ms is None:
            # Simulate real phone wall-clock time
            wall_start_ms = time.time_ns() // 1000000
        payload = {
            'wav_path': str(wav_path),
            'wall_start_ms': wall_start_ms,
            'candidate': candidate,
            'paid': paid
        }
        if csv_path:
            payload['csv_path'] = str(Path(csv_path).resolve(strict=True))
        status, data, _ = self._request('POST', '/api/v1/ingest-chunk', body=payload)
        if status != 200:
            raise RuntimeError(f'upload_chunk failed ({status}): {data}')
        return data

    def upload_chunk_multipart(self, wav_path, csv_path=None, wall_start_ms=None, candidate='both', paid=False):
        wav_path = Path(wav_path).resolve(strict=True)
        wav_bytes = wav_path.read_bytes()
        if wall_start_ms is None:
            wall_start_ms = time.time_ns() // 1000000
        boundary = f'----Brain2PhoneSim{time.time_ns()}'
        body = bytearray()

        def add_field(name, value):
            body.extend(f'--{boundary}\r\n'.encode('utf-8'))
            body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode('utf-8'))
            body.extend(f'{value}\r\n'.encode('utf-8'))

        def add_file(name, filename, data, mime='application/octet-stream'):
            body.extend(f'--{boundary}\r\n'.encode('utf-8'))
            body.extend(f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode('utf-8'))
            body.extend(f'Content-Type: {mime}\r\n\r\n'.encode('utf-8'))
            body.extend(data)
            body.extend(b'\r\n')

        add_field('wall_start_ms', str(wall_start_ms))
        add_field('candidate', candidate)
        add_field('paid', 'true' if paid else 'false')
        add_file('wav', wav_path.name, wav_bytes, 'audio/wav')
        if csv_path:
            csv_path = Path(csv_path).resolve(strict=True)
            add_file('csv', csv_path.name, csv_path.read_bytes(), 'text/csv')

        body.extend(f'--{boundary}--\r\n'.encode('utf-8'))
        headers = {'Content-Type': f'multipart/form-data; boundary={boundary}'}
        status, data, _ = self._request('POST', '/api/v1/ingest-chunk', body=bytes(body), headers=headers)
        if status != 200:
            raise RuntimeError(f'upload_chunk_multipart failed ({status}): {data}')
        return data


def run_selftest(client, apply_correction=False):
    """Automated simulation checking status, review queue, clip audio streaming and corrections."""
    print('[Sim] 1. Checking /api/v1/status...')
    st = client.get_status()
    counts = st.get('counts', {})
    pending = st.get('pending_review_candidate_rows', 0)
    print(f"     Status OK: {counts.get('recording', 0)} recordings, {counts.get('session', 0)} sessions, "
          f"{pending} pending review rows")

    print('[Sim] 2. Querying /api/v1/review-queue...')
    q = client.get_review_queue(limit=5, grouped=True)
    segments = q.get('segments', [])
    print(f"     Review queue returned {len(segments)} grouped turns (total: {q.get('total')})")

    if segments:
        turn = segments[0]
        turn_id = turn['turn_id']
        print(f"[Sim] 3. Fetching clip metadata for turn {turn_id}...")
        meta = client.get_clip_metadata(turn_id)
        print(f"     Metadata OK: duration={meta.get('duration_ms')} ms, spans={len(meta.get('source_spans', []))}")

        if meta.get('available'):
            print(f"[Sim] 4. Streaming trimmed WAV clip for turn {turn_id}...")
            wav_bytes, headers = client.download_clip_wav(turn_id)
            print(f"     Received {len(wav_bytes)} bytes WAV (Content-Type: {headers.get('Content-Type')})")
            assert wav_bytes[:4] == b'RIFF', 'WAV must start with RIFF'
            assert wav_bytes[8:12] == b'WAVE', 'WAV must contain WAVE'
            print('     WAV format validated successfully!')
        else:
            print('     (Source WAV not available on disk for this turn, skipped audio stream check)')

        if apply_correction:
            print(f"[Sim] 5. Submitting human approval correction for turn {turn_id}...")
            corr = client.correct_turn(turn_id, candidate='A', status='accepted')
            print(f"     Correction response: {corr}")
        else:
            print("     (Skipped live correction mutation; pass --apply-correction to test writes)")

    print('[Sim] All simulation steps completed successfully!')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', default='http://127.0.0.1:8765', help='Brain2 server URL')
    sub = parser.add_subparsers(dest='action')

    sub.add_parser('status', help='Query server status')
    q_parser = sub.add_parser('queue', help='Query review queue')
    q_parser.add_argument('--limit', type=int, default=20)
    q_parser.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')

    c_parser = sub.add_parser('clip', help='Download or inspect turn audio clip')
    c_parser.add_argument('segment_id')
    c_parser.add_argument('--out', help='Output WAV filename')
    c_parser.add_argument('--json-only', action='store_true', help='Metadata only')

    corr_parser = sub.add_parser('correct', help='Submit human correction')
    corr_parser.add_argument('segment_id')
    corr_parser.add_argument('--candidate', choices=['A', 'B', 'both'], default='both')
    corr_parser.add_argument('--label', choices=['owner', 'other', 'uncertain', 'overlap', 'noise'])
    corr_parser.add_argument('--status', choices=['accepted', 'needs_review', 'rejected'])
    corr_parser.add_argument('--text')

    up_parser = sub.add_parser('upload', help='Upload recording chunk')
    up_parser.add_argument('wav')
    up_parser.add_argument('--csv')
    up_parser.add_argument('--wall-ms', type=int, help='Phone epoch ms timestamp')
    up_parser.add_argument('--multipart', action='store_true')
    up_parser.add_argument('--paid', action='store_true', help='Authorize Vertex transcription on cache miss')

    s_parser = sub.add_parser('selftest', help='Run automated verification against server')
    s_parser.add_argument('--apply-correction', action='store_true', help='Test live correction write')

    args = parser.parse_args()
    client = PhoneClient(args.server)

    if not args.action or args.action == 'selftest':
        run_selftest(client, apply_correction=getattr(args, 'apply_correction', False))
    elif args.action == 'status':
        print(json.dumps(client.get_status(), indent=2))
    elif args.action == 'queue':
        print(json.dumps(client.get_review_queue(candidate=args.candidate, limit=args.limit), indent=2))
    elif args.action == 'clip':
        if args.json_only:
            print(json.dumps(client.get_clip_metadata(args.segment_id), indent=2))
        else:
            wav_bytes, headers = client.download_clip_wav(args.segment_id)
            if args.out:
                Path(args.out).write_bytes(wav_bytes)
                print(f'Wrote {len(wav_bytes)} bytes to {args.out}')
            else:
                print(f'Downloaded {len(wav_bytes)} bytes WAV. X-Duration-Ms: {headers.get("X-Duration-Ms")}')
    elif args.action == 'correct':
        res = client.correct_turn(args.segment_id, args.candidate, args.label, args.status, args.text)
        print(json.dumps(res, indent=2))
    elif args.action == 'upload':
        if args.multipart:
            res = client.upload_chunk_multipart(args.wav, args.csv, args.wall_ms, paid=args.paid)
        else:
            res = client.upload_chunk(args.wav, args.csv, args.wall_ms, paid=args.paid)
        print(json.dumps(res, indent=2))


if __name__ == '__main__':
    main()
