"""Tiny web server (standard library only): static files plus a JSON API.

The UI tier is a single-page web app in the ``web`` folder. This module only
moves JSON between the browser and the logic tier, so there is nothing to
install: ``python app.py`` is enough.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from logic.exceptions import IdentityError, ValidationError

if getattr(sys, "frozen", False):
    WEB_DIR = os.path.join(getattr(sys, "_MEIPASS"), "web")
else:
    WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
Handler = Callable[[dict, dict], Any]
_LOCK = threading.Lock()
MAX_BODY = 1_000_000
TOKEN_MARK = b"<!--PS_TOKEN-->"
def security_headers(nonce: str | None = None, connect: str = "") -> tuple[tuple[str, str], ...]:
    """Headers sent with every response; the page response also carries a script nonce.

    ``connect`` is the sign-in project's origin. It is the only host the page may talk
    to, and it is empty when the app has not been told where its project is.
    """
    script = "script-src 'self'" + (" 'nonce-%s'" % nonce if nonce else "")
    sources = "connect-src 'self'" + (" " + connect if connect else "")
    return (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Content-Security-Policy",
         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; %s; %s; frame-ancestors 'none'" % (script, sources)),
    )


def resolve_static(root: str, path: str) -> str | None:
    """The real file a request may serve, or None when it must be refused.

    Both sides are resolved, so a symlink inside the web root that points outside it
    is refused as well as a path that walks out with "..".
    """
    base = os.path.normpath(root)
    lexical = os.path.normpath(os.path.join(root, path.lstrip("/")))
    if not (lexical == base or lexical.startswith(base + os.sep)):
        return None
    full = os.path.realpath(lexical)
    real_root = os.path.realpath(root)
    if not (full == real_root or full.startswith(real_root + os.sep)) or not os.path.isfile(full):
        return None
    return full


def page_with_token(data: bytes, token: str, page_config: dict | None = None) -> tuple[bytes, str]:
    """Put the run token and the project settings in the page, and nonce every inline script.

    Both are written with json.dumps and the angle brackets are escaped, so neither can
    end the string or the script element it sits in. The page settings carry the project
    URL and the public anon key, never a privileged key, and never reach the repository:
    they are read from the machine's environment when the app starts.
    """
    nonce = secrets.token_urlsafe(16)

    def literal_of(value: Any) -> str:
        return (json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e")
                .replace("&", "\\u0026"))

    literal = literal_of(token)
    script = ('<script nonce="%s">window.PS_TOKEN=%s;window.PS_SUPABASE=%s;</script>'
              % (nonce, literal, literal_of(page_config) if page_config else "null")).encode("utf-8")
    if TOKEN_MARK in data:
        data = data.replace(TOKEN_MARK, script)
    elif b"</head>" in data:                       # a page built before the marker existed
        data = data.replace(b"</head>", script + b"</head>", 1)
    else:
        data = script + data
    return data.replace(b"<script>", ('<script nonce="%s">' % nonce).encode("utf-8")), nonce


def make_server(routes: dict[str, Handler], host: str, port: int, token: str | None = None,
                page_config: dict | None = None) -> ThreadingHTTPServer:
    """Build the server. ``routes`` maps ``/api/name`` to ``fn(query, body)``.

    Every ``/api`` call must carry the per-run token that the served page embeds,
    and requests that arrive with a foreign ``Origin`` are refused. The token is
    regenerated on each start, so it never survives a restart. Who the caller is comes
    from the ``Authorization`` header, which is put on the request as ``_auth`` and
    handed to the routes; a ``_auth`` a caller writes in the URL is overwritten.
    """
    token = token or secrets.token_urlsafe(32)

    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "ParkSense"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:   # keep the console quiet
            return

        def _send(self, status: int, payload: bytes, ctype: str, nonce: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            for name, value in security_headers(nonce, getattr(self.server, "connect_origin", "")):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(payload)

        def _bearer(self) -> str:
            """The access token this request carries, or an empty string."""
            value = self.headers.get("Authorization") or ""
            return value[7:].strip() if value[:7].lower() == "bearer " else ""

        def _same_origin(self) -> bool:
            """Refuse a request that carries an Origin other than this app's own.

            The allowed origins are built from the socket the server bound to, not from
            the request. A request with no Origin is allowed, which local tooling needs;
            that means this check only refuses browser cross-origin calls, and the token
            is what protects everything else.
            """
            origin = self.headers.get("Origin")
            if not origin:
                return True
            return origin in getattr(self.server, "allowed_origins", frozenset())

        def _token_ok(self) -> bool:
            presented = self.headers.get("X-PS-Token") or ""
            if not presented.isascii() or len(presented) != len(token):
                return False
            return secrets.compare_digest(presented, token)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _api(self, method: str) -> None:
            if not self._same_origin():
                self._json(403, {"error": "This page cannot use the app."})
                return
            if not self._token_ok():
                self._json(403, {"error": "This page cannot use the app."})
                return
            url = urlparse(self.path)
            handler = routes.get(url.path)
            if handler is None:
                self._json(404, {"error": "Unknown action"})
                return
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            query.pop("_auth", None)
            query["_auth"] = self._bearer()
            body: dict = {}
            if method == "POST":
                raw_len = self.headers.get("Content-Length") or ""
                if not re.fullmatch(r"[0-9]{1,12}", raw_len) or int(raw_len) > MAX_BODY:
                    self._json(413, {"error": "That request is too large."})
                    return
                size = int(raw_len)
                raw = self.rfile.read(size) if size else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    self._json(400, {"error": "Bad request body"})
                    return
            try:
                with _LOCK:
                    result = handler(query, body)
            except IdentityError as exc:
                self._json(exc.http_status, {"error": exc.message, "code": exc.code})
                return
            except ValidationError as exc:
                self._json(400, {"error": str(exc), "rule": getattr(exc, "rule", "")})
                return
            except Exception:                               # never leak a traceback page
                print("request failed:", file=sys.stderr)
                traceback.print_exc()
                self._json(500, {"error": "Something went wrong. Nothing was saved."})
                return
            self._json(200, result)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path.startswith("/api/"):
                self._api("GET")
                return
            if path in ("", "/"):
                path = "/index.html"
            full = resolve_static(WEB_DIR, path)
            if full is None:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as fh:
                data = fh.read()
            nonce = None
            if full == os.path.join(os.path.realpath(WEB_DIR), "index.html"):
                data, nonce = page_with_token(data, token, getattr(self.server, "page_config", None))
            self._send(200, data, ctype, nonce)

        def do_POST(self) -> None:
            if urlparse(self.path).path.startswith("/api/"):
                self._api("POST")
            else:
                self._send(404, b"Not found", "text/plain; charset=utf-8")

    server = ThreadingHTTPServer((host, port), RequestHandler)
    bound_host, bound_port = server.server_address[0], server.server_address[1]
    names = {bound_host}
    if bound_host in ("127.0.0.1", "::1", "0.0.0.0", "::", ""):
        names |= {"127.0.0.1", "localhost", "[::1]"}
    server.allowed_origins = frozenset("http://%s:%d" % (name, bound_port) for name in names)
    server.page_config = page_config
    server.connect_origin = str((page_config or {}).get("url") or "")
    return server
