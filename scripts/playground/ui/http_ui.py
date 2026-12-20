"""Exact local routes, same-origin token admission, and inherited readonly HC relay."""
import hmac
import json
import re

from jobs import Busy

ASSETS = {'/playground/day/': ('daily.html', 'text/html; charset=utf-8'),
          '/playground/daily.js': ('daily.js', 'text/javascript; charset=utf-8'),'/playground/': ('index.html', 'text/html; charset=utf-8'),
          '/playground/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/playground/style.css': ('style.css', 'text/css; charset=utf-8')}


def decode_body(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate field')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)


class PortalMixin:
    def _host_allowed(self):
        hosts = self.headers.get_all('Host') or []
        return (len(hosts) == 1 and re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?', hosts[0].lower())
                and not self.headers.get('Upgrade'))

    def _reply(self, status, value=b'', mime='application/json; charset=utf-8'):
        body = value if isinstance(value, bytes) else json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        for key, content in [('Content-Type', mime), ('Content-Length', str(len(body))),
                             ('Cache-Control', 'no-store'), ('Connection', 'close'),
                             ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'),
                             ('X-Frame-Options', 'DENY'), ('X-HC-Environment', 'playground'),
                             ('X-HC-Physical-Execution', 'disabled'),
                             ('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")]:
            self.send_header(key, content)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        if not self.path.startswith('/playground'):
            return super().do_GET()
        if not self._host_allowed():
            return self._reply(403)
        try:
            if self.path in ASSETS:
                name, mime = ASSETS[self.path]
                body = (self.server.assets / name).read_bytes()
                if name in ('index.html', 'daily.html'):
                    body = body.replace(b'__CSRF_TOKEN__', self.server.csrf_token.encode())
                return self._reply(200, body, mime)
            if self.path == '/playground/api/status':
                return self._reply(200, self.server.jobs.status())
            return self._reply(404)
        except Exception:
            return self._reply(503, dict(ok=False, error='Az állapot most nem olvasható.'))

    do_HEAD = do_GET

    def do_POST(self):
        if self.path not in ('/playground/api/run', '/playground/api/reset'):
            return self.deny(405)
        try:
            origins = self.headers.get_all('Origin') or []
            tokens = self.headers.get_all('X-HC-Playground-Token') or []
            if (not self._host_allowed() or origins != ['http://' + self.headers['Host']]
                or len(tokens) != 1 or not hmac.compare_digest(tokens[0], self.server.csrf_token)):
                return self._reply(403)
            lengths = self.headers.get_all('Content-Length') or []
            if self.headers.get('Transfer-Encoding') or len(lengths) != 1 or not lengths[0].isdigit():
                return self._reply(400)
            length = int(lengths[0])
            if not 0 < length <= 256:
                return self._reply(413)
            if self.headers.get_all('Content-Type') != ['application/json']:
                return self._reply(415)
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self._reply(400)
            value = decode_body(raw)
            result = self.server.jobs.reset(value) if self.path.endswith('/reset') else self.server.jobs.submit(value)
            return self._reply(200 if result['duplicate'] else 202, result)
        except Busy:
            return self._reply(409, dict(ok=False, error='Már fut egy gyakorlat, vagy a napló megtelt.'))
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return self._reply(400, dict(ok=False, error='Érvénytelen gyakorlatkérés.'))
        except Exception:
            return self._reply(503, dict(ok=False, error='A gyakorlat nem indítható. Nincs automatikus ismétlés.'))
