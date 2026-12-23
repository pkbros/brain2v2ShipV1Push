"""Lightweight local HTTP server for companion app ingestion and review control.

Standard library only: zero external web framework dependencies.
Endpoints:
  GET  /api/v1/status           - Database, review queue and memory status counts
  GET  /api/v1/health           - Liveness probe (auth-exempt)
  GET  /api/v1/review-queue     - Unresolved turns with provenance and candidate views
  POST /api/v1/correct          - Apply human correction overlay
  GET  /api/v1/clip/<segment_id>- Dynamic trimmed playable WAV clip (or JSON metadata)
  POST /api/v1/ingest-chunk     - Ingest recording chunk with phone wall-clock time
  POST /api/v1/mcp              - Remote JSON-RPC 2.0 MCP endpoint (dispatch)
  GET  /api/v1/mcp/<secret>     - Same MCP endpoint, secret in URL path (auth)
  DELETE /api/v1/mcp[/<secret>]  - MCP session termination (200 {})
  GET  /.well-known/oauth-protected-resource / oauth-authorization-server
                                - RFC 8414 / MCP OAuth 2.1 discovery (ChatGPT)
  POST /oauth/register          - RFC 7591 dynamic client registration
  GET|POST /oauth/authorize     - PIN/access-key login screen -> auth code
  POST /oauth/token             - Authorization-code / refresh-token exchange
"""
import base64
import hashlib
import hmac
import html
import http.server
import json
import os
import re
import time
import urllib.parse
from pathlib import Path
from .config import runtime, get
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


def valid_oauth_token(key):
    """Deterministic stateless access token derived from SHIPV1_API_KEY.

    Survives container restarts with zero database state: anyone presenting
    either the raw API key or this derived token is authenticated.
    """
    return hmac.new(key.encode(), b'brain2-mcp-oauth-v2', hashlib.sha256).hexdigest()


def _valid_tokens(key):
    if not key:
        return ()
    return (key, valid_oauth_token(key))


def _token_matches(token, key):
    """Constant-time check: token equals raw key or its derived OAuth token."""
    if not token or not key:
        return False
    return any(hmac.compare_digest(str(token), candidate)
               for candidate in _valid_tokens(key))


def _flatten_qs(qs):
    return {k: v[0] if v else '' for k, v in qs.items()}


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
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers',
                         'Content-Type, Accept, Authorization, X-API-Key, '
                         'Mcp-Session-Id, MCP-Protocol-Version')

    # -- MCP OAuth 2.1 / auth helpers -------------------------------------
    # Paths that are public by design (discovery + login screen). The
    # /api/v1/mcp/.well-known/... alias must win over the <secret> suffix.
    _PROTECTED_RESOURCE_PATHS = (
        '/.well-known/oauth-protected-resource',
        '/api/v1/mcp/.well-known/oauth-protected-resource',
    )
    _AUTH_SERVER_PATHS = (
        '/.well-known/oauth-authorization-server',
        '/.well-known/openid-configuration',
        '/api/v1/mcp/.well-known/oauth-authorization-server',
        '/api/v1/mcp/.well-known/openid-configuration',
    )

    def _base_url(self):
        """Public base URL honoring Cloud Run forwarded headers."""
        host = (self.headers.get('X-Forwarded-Host') or self.headers.get('Host')
                or '127.0.0.1').split(',')[0].strip()
        proto = (self.headers.get('X-Forwarded-Proto') or '').split(',')[0].strip().lower()
        if not proto:
            if self.headers.get('X-Forwarded-Host') or '.run.app' in (self.headers.get('Host') or ''):
                proto = 'https'
            else:
                proto = 'http'
        return f'{proto}://{host}'

    @staticmethod
    def _mcp_secret_from_path(path):
        """URL secret in /api/v1/mcp/<secret>, or '' for plain /api/v1/mcp."""
        prefix = '/api/v1/mcp/'
        if not path.startswith(prefix):
            return ''
        rest = path[len(prefix):]
        if not rest or '/' in rest or rest.startswith('.well-known'):
            return ''
        return urllib.parse.unquote(rest)

    @classmethod
    def _is_mcp_path(cls, path):
        return path == '/api/v1/mcp' or bool(cls._mcp_secret_from_path(path))

    def _is_authorized(self, path, params=None):
        """Optional SHIPV1_API_KEY gate for /api/v1/mcp* (MCP OAuth protection).

        Accepts the raw key OR its deterministic derived OAuth token via
        Authorization: Bearer, X-API-Key, ?key=, or /api/v1/mcp/<secret>.
        """
        if not self._is_mcp_path(path):
            return True
        api_key = get('API_KEY', '')
        if not api_key:
            return True
        if isinstance(params, dict) and _token_matches(params.get('key', ''), api_key):
            return True
        if _token_matches(self._mcp_secret_from_path(path), api_key):
            return True
        if _token_matches(self.headers.get('X-API-Key', ''), api_key):
            return True
        scheme, _, token = self.headers.get('Authorization', '').partition(' ')
        return scheme.lower() == 'bearer' and _token_matches(token.strip(), api_key)

    def _send_unauthorized(self, path):
        """401, with MCP OAuth discovery header on the MCP endpoint."""
        extra = None
        if self._is_mcp_path(path) or path in self._PROTECTED_RESOURCE_PATHS:
            base = self._base_url()
            extra = {'WWW-Authenticate':
                     f'Bearer resource_metadata="{base}/.well-known/oauth-protected-resource"'}
        self.send_json(401, {'error': 'Unauthorized', 'status': 401}, extra_headers=extra)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def send_json(self, status_code, data, extra_headers=None):
        encoded = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(encoded)

    def send_error_json(self, status_code, message):
        self.send_json(status_code, {'error': message, 'status': status_code})

    def send_html(self, status_code, markup):
        encoded = markup.encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(encoded)

    def send_empty(self, status_code):
        self.send_response(status_code)
        self.send_header('Content-Length', '0')
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        path, params = parse_query(self.path)
        try:
            # OAuth discovery / login are public: ChatGPT hits them before
            # it has any token. Check them before the API-key gate.
            if (path in self._PROTECTED_RESOURCE_PATHS or path.rstrip('/')
                    in self._PROTECTED_RESOURCE_PATHS
                    # RFC 9728 insertion form: /.well-known/oauth-protected-resource/api/v1/mcp
                    or path.startswith('/.well-known/oauth-protected-resource/')):
                self.handle_oauth_protected_resource()
                return
            if path in self._AUTH_SERVER_PATHS:
                self.handle_oauth_authorization_server()
                return
            if path == '/oauth/authorize':
                self.handle_get_oauth_authorize(params)
                return
            if not self._is_authorized(path, params):
                self._send_unauthorized(path)
                return
            if path == '/api/v1/health':
                self.send_json(200, {'ok': True, 'status': 'ok'})
            elif path == '/api/v1/status':
                self.handle_get_status()
            elif path == '/api/v1/review-queue':
                self.handle_get_review_queue(params)
            elif path.startswith('/api/v1/clip/'):
                segment_id = path[len('/api/v1/clip/'):]
                self.handle_get_clip(segment_id, params)
            elif self._is_mcp_path(path):
                self.handle_get_mcp()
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
            if path == '/oauth/register':
                self.handle_oauth_register(body)
                return
            if path == '/oauth/authorize':
                self.handle_post_oauth_authorize(body, content_type)
                return
            if path == '/oauth/token':
                self.handle_oauth_token(body, content_type)
                return
            if not self._is_authorized(path, params):
                self._send_unauthorized(path)
                return
            if path == '/api/v1/correct':
                self.handle_post_correct(body, content_type)
            elif path == '/api/v1/ingest-chunk':
                self.handle_post_ingest_chunk(body, content_type)
            elif path == '/api/v1/research-chunk':
                self.handle_post_research_chunk(body, content_type)
            elif self._is_mcp_path(path):
                self.handle_mcp_rpc(body)
            else:
                self.send_error_json(404, f'Unknown endpoint: {path}')
        except ValueError as e:
            self.send_error_json(400, str(e))
        except Exception as e:
            self.send_error_json(500, f'Internal error: {e}')

    def do_DELETE(self):
        path, params = parse_query(self.path)
        try:
            if self._is_mcp_path(path):
                if not self._is_authorized(path, params):
                    self._send_unauthorized(path)
                    return
                # MCP Streamable HTTP session-termination handshake.
                self.send_json(200, {})
                return
            self.send_error_json(404, f'Unknown endpoint: {path}')
        except Exception as e:
            self.send_error_json(500, f'Internal error: {e}')

    # -- MCP OAuth 2.1 (ChatGPT "Authentication: OAuth") -------------------
    def handle_oauth_protected_resource(self):
        base = self._base_url()
        self.send_json(200, {
            'resource': f'{base}/api/v1/mcp',
            'authorization_servers': [base],
        })

    def handle_oauth_authorization_server(self):
        base = self._base_url()
        self.send_json(200, {
            'issuer': base,
            'authorization_endpoint': f'{base}/oauth/authorize',
            'token_endpoint': f'{base}/oauth/token',
            'registration_endpoint': f'{base}/oauth/register',
            'response_types_supported': ['code'],
            'grant_types_supported': ['authorization_code', 'refresh_token'],
            'token_endpoint_auth_methods_supported':
                ['none', 'client_secret_post', 'client_secret_basic'],
            'code_challenge_methods_supported': ['S256', 'plain'],
            'scopes_supported': ['mcp', 'read'],
        })

    def handle_oauth_register(self, body):
        """RFC 7591 dynamic client registration (ChatGPT auto-registers)."""
        data = {}
        if body:
            try:
                parsed = json.loads(body.decode('utf-8'))
                if isinstance(parsed, dict):
                    data = parsed
            except Exception:
                data = {}
        resp = {
            'client_id': 'brain2-chatgpt-client',
            'client_secret': 'not-required',
            'client_id_issued_at': int(time.time()),
            'redirect_uris': data.get('redirect_uris', []),
            'grant_types': ['authorization_code', 'refresh_token'],
            'response_types': ['code'],
            'token_endpoint_auth_method': 'none',
        }
        if data.get('client_name'):
            resp['client_name'] = data['client_name']
        self.send_json(201, resp)

    def handle_get_oauth_authorize(self, params):
        # Some clients submit the login straight as a GET; handle that too.
        if 'access_key' in params or 'password' in params:
            form = {k: (v if isinstance(v, str) else v[0]) for k, v in params.items()}
            self._submit_oauth_authorize(form)
            return
        hidden = ''
        for name in ('redirect_uri', 'state', 'client_id', 'code_challenge',
                     'code_challenge_method', 'response_type', 'scope'):
            value = params.get(name, '')
            if isinstance(value, list):
                value = value[0] if value else ''
            hidden += (f'<input type="hidden" name="{html.escape(name, quote=True)}" '
                       f'value="{html.escape(str(value), quote=True)}">\n')
        markup = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Brain2 - Authorize MCP access</title>
<style>
  body {{ margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
         background:#0b1220; color:#e6edf3; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }}
  .card {{ width:min(92vw,380px); background:#111c30; border:1px solid #263650; border-radius:14px;
          padding:28px 24px; box-shadow:0 12px 40px rgba(0,0,0,.45); }}
  h1 {{ font-size:20px; margin:0 0 6px; }} p {{ color:#9fb0c3; font-size:14px; margin:0 0 18px; }}
  label {{ display:block; font-size:13px; color:#9fb0c3; margin-bottom:6px; }}
  input[type=password] {{ width:100%; box-sizing:border-box; padding:11px 12px; border-radius:8px;
          border:1px solid #33475f; background:#0b1220; color:#e6edf3; font-size:15px; }}
  button {{ width:100%; margin-top:16px; padding:11px 12px; border:0; border-radius:8px;
          background:#2f81f7; color:#fff; font-size:15px; font-weight:600; cursor:pointer; }}
  button:hover {{ background:#388bfd; }}
</style></head><body><main class="card">
<h1>Brain2 MCP</h1>
<p>Enter your Brain2 Access Key / Password to authorize this MCP client.</p>
<form method="post" action="/oauth/authorize">
{hidden}  <label for="access_key">Brain2 Access Key / Password</label>
  <input type="password" id="access_key" name="access_key" required autofocus autocomplete="current-password">
  <button type="submit">Authorize</button>
</form></main></body></html>"""
        self.send_html(200, markup)

    def _submit_oauth_authorize(self, form):
        """Validate the access key; on success 302 back with a signed code.

        The code is stateless: ``<ts>.<hmac(key, "authcode:<ts>")>`` so
        /oauth/token can verify it 10 minutes later without any storage.
        """
        redirect_uri = form.get('redirect_uri', '')
        access_key = (form.get('access_key') or form.get('password')
                      or form.get('api_key') or form.get('key') or '')
        key = get('API_KEY', '')
        if key and not _token_matches(str(access_key), key):
            self.send_html(401, """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Invalid Brain2 Access Key</title></head><body style="background:#0b1220;color:#e6edf3;
font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0">
<main><h1>Invalid Brain2 Access Key</h1><p>The access key you entered is incorrect.</p>
<p><a href="/oauth/authorize" style="color:#58a6ff">Try again</a></p></main></body></html>""")
            return
        if not redirect_uri:
            self.send_html(400, """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Missing redirect_uri</title></head><body style="background:#0b1220;color:#e6edf3;
font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0">
<main><h1>Missing redirect_uri</h1><p>This authorization request is invalid.</p></main></body></html>""")
            return
        ts = str(int(time.time()))
        sig = hmac.new(key.encode(), f'authcode:{ts}'.encode(), hashlib.sha256).hexdigest()
        query = {'code': f'{ts}.{sig}'}
        if form.get('state'):
            query['state'] = form['state']
        separator = '&' if '?' in redirect_uri else '?'
        location = redirect_uri + separator + urllib.parse.urlencode(query)
        self.send_response(302)
        self.send_header('Location', location)
        self.send_header('Content-Length', '0')
        self.send_cors_headers()
        self.end_headers()

    def handle_post_oauth_authorize(self, body, content_type):
        if 'application/json' in content_type and body:
            try:
                parsed = json.loads(body.decode('utf-8'))
                form = {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}
            except Exception:
                form = {}
        else:
            form = _flatten_qs(urllib.parse.parse_qs(body.decode('utf-8', errors='replace')))
        self._submit_oauth_authorize(form)

    def handle_oauth_token(self, body, content_type):
        form = {}
        if body:
            text = body.decode('utf-8', errors='replace')
            if 'application/json' in content_type:
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        form = {str(k): str(v) for k, v in parsed.items()}
                except Exception:
                    form = {}
            else:
                form = _flatten_qs(urllib.parse.parse_qs(text))
        key = get('API_KEY', '')
        access_token = valid_oauth_token(key) if key else 'open-access'
        grant_type = form.get('grant_type', '')
        if grant_type == 'refresh_token':
            pass  # Stateless: the refresh token IS the (derived) access token.
        elif grant_type in ('authorization_code', ''):
            code = form.get('code', '')
            if key and code:
                if not self._verify_auth_code(code, key):
                    self.send_json(400, {'error': 'invalid_grant',
                                         'error_description': 'Invalid or expired authorization code'})
                    return
            elif key and grant_type == 'authorization_code':
                self.send_json(400, {'error': 'invalid_grant',
                                     'error_description': 'Missing authorization code'})
                return
        else:
            self.send_json(400, {'error': 'unsupported_grant_type',
                                 'error_description': f'Unsupported grant_type: {grant_type}'})
            return
        self.send_json(200, {
            'access_token': access_token,
            'token_type': 'Bearer',
            'expires_in': 31536000,
            'refresh_token': access_token,
            'scope': 'mcp read',
        })

    @staticmethod
    def _verify_auth_code(code, key):
        try:
            ts_str, sig = str(code).split('.', 1)
            delta = int(time.time()) - int(ts_str)
        except Exception:
            return False
        if delta < -60 or delta >= 600:
            return False
        expected = hmac.new(key.encode(), f'authcode:{ts_str}'.encode(),
                            hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def handle_get_mcp(self):
        # Stateless JSON-only server: per MCP 2025-03-26 Streamable HTTP a
        # GET SSE stream is unsupported -> 405 tells clients to just POST.
        if 'text/event-stream' in (self.headers.get('Accept', '') or ''):
            self.send_json(405, {'error': 'Method Not Allowed'})
            return
        self.send_json(200, {'ok': True, 'name': 'brain2-shipv2', 'version': '2.0.0',
                             'protocol': 'mcp-streamable-http'})

    def handle_get_status(self):
        status_data = store.status()
        self.send_json(200, {'ok': True, **status_data})

    def handle_get_review_queue(self, params):
        candidate = params.get('candidate', 'both')
        cand_arg = CANDIDATES[1] if candidate in ('A', 'B') else candidate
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
        target = '*' if candidate == 'both' else CANDIDATES[1]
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

    def _dispatch_mcp_one(self, msg):
        """Dispatch one JSON-RPC message; None means notification (no reply)."""
        if not isinstance(msg, dict):
            return {'jsonrpc': '2.0', 'id': None,
                    'error': {'code': -32600, 'message': 'Request must be an object'}}
        if 'id' not in msg:
            # Notification (e.g. notifications/initialized): best-effort
            # dispatch for any handled method, but never a JSON-RPC reply.
            try:
                from . import mcp_server
                with mcp_server.suppress_remote_proxy():
                    mcp_server.dispatch(msg)
            except Exception:
                pass
            return None
        try:
            from . import mcp_server
            # Inside the HTTP server, never proxy back out to SHIPV1_REMOTE_URL.
            with mcp_server.suppress_remote_proxy():
                resp = mcp_server.dispatch(msg)
        except Exception as e:
            return {'jsonrpc': '2.0', 'id': msg.get('id'),
                    'error': {'code': -32000, 'message': str(e)}}
        return {'jsonrpc': '2.0', 'id': msg['id'], 'result': resp}

    def handle_mcp_rpc(self, body):
        """Streamable HTTP MCP: single or batched JSON-RPC 2.0 per POST.

        Notifications (no ``id``) get HTTP 202 Accepted with an empty body,
        per the MCP Streamable HTTP spec.
        """
        try:
            payload = json.loads(body.decode('utf-8')) if body else {}
        except Exception as e:
            self.send_json(200, {'jsonrpc': '2.0', 'id': None,
                                   'error': {'code': -32700, 'message': str(e)}})
            return
        if isinstance(payload, list):
            responses = []
            for msg in payload:
                resp = self._dispatch_mcp_one(msg)
                if resp is not None:
                    responses.append(resp)
            if not responses:
                self.send_empty(202)
                return
            self.send_json(200, responses)
            return
        resp = self._dispatch_mcp_one(payload)
        if resp is None:
            self.send_empty(202)
            return
        self.send_json(200, resp)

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
        # Default paid from SHIPV1_DEFAULT_PAID (e.g. '1' on Cloud Run) so phone
        # uploads run paid Gemini transcription/extraction unless the client
        # explicitly passes paid=false.
        paid = str(get('DEFAULT_PAID', '0')).strip().lower() in ('1', 'true', 'yes')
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
                paid_value = data['paid']
                paid = (paid_value.strip().lower() in ('1', 'true', 'yes')
                        if isinstance(paid_value, str) else bool(paid_value))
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
        cand_arg = CANDIDATES[1] if candidate in ('A', 'B', 'both') else candidate
        # The Android relay deletes its local queued chunk as soon as it gets
        # HTTP 200.  Therefore HTTP 200 MUST mean the chunk was fully processed
        # and persisted; any failure must return 5xx so the phone keeps/retries
        # the chunk.  Async mode is opt-in via SHIPV1_ALLOW_ASYNC_INGEST=1 only.
        async_requested = (
            ('multipart/form-data' in content_type and fields.get('async', '').lower() in ('1', 'true', 'yes'))
            or ('application/json' in content_type and data.get('async'))
        )
        allow_async = str(get('ALLOW_ASYNC_INGEST', '0')).strip().lower() in ('1', 'true', 'yes')
        async_mode = bool(async_requested and allow_async)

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


def _default_host():
    # SHIPV1_HOST is set to 0.0.0.0 in the Docker image; locally stay on loopback.
    return os.environ.get('SHIPV1_HOST', '127.0.0.1')


def _default_port():
    try:
        return int(os.environ.get('PORT', 8765))
    except ValueError:
        return 8765


def create_server(host=None, port=None):
    server = http.server.ThreadingHTTPServer(
        (host or _default_host(), _default_port() if port is None else port),
        Brain2RequestHandler)
    return server


def serve(host=None, port=None):
    from .cloud_sync import pull_from_persist
    pull_from_persist()
    host = host or _default_host()
    port = _default_port() if port is None else port
    server = create_server(host, port)
    print(f'Brain2 HTTP server listening on http://{host}:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
