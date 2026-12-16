"""A small stand-in for the Supabase auth service, for tests and for screenshots.

It answers the same requests the app and the provisioning script make, in the same
shapes: the password grant, the refresh grant, ``/auth/v1/user``, and the three admin
calls the provisioning script uses. Nothing here talks to a real project, so the tests
need no key, no network and no account.

    fake = FakeSupabase()
    fake.add_user("driver@example.test", "secret-1", sub="00000000-0000-0000-0000-000000000009")
    fake.start()                      # a real HTTP server on 127.0.0.1
    ... fake.url ...                  # e.g. http://127.0.0.1:41234
    fake.stop()

``mode`` makes it behave like a project that cannot answer, which is the state the app
has to show differently from a wrong password: ``"ok"``, ``"error"`` (503 on everything)
or ``"down"`` (the server closes the connection).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SERVICE_KEY = "fake-service-role-key-not-a-real-one"
ANON_KEY = "fake-anon-key-not-a-real-one"


class FakeSupabase:
    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.refresh: dict[str, str] = {}
        self.mode = "ok"
        self.token_delay = 0.0      # seconds the token endpoint holds a request open
        self.token_hits = 0         # how many times the token endpoint was entered
        self.calls: list[str] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ setup
    def add_user(self, email: str, password: str, sub: str | None = None, confirmed: bool = True) -> str:
        sub = sub or str(uuid.uuid4())
        self.users[sub] = {"id": sub, "email": email, "password": password,
                           "email_confirmed_at": "2026-12-14T00:00:00Z" if confirmed else None,
                           "user_metadata": {}}
        return sub

    def start(self) -> str:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "FakeGoTrue"
            sys_version = ""

            def log_message(self, *args) -> None:
                return

            def _send(self, status: int, payload: dict | None = None) -> None:
                body = json.dumps(payload or {}).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "authorization, apikey, content-type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
                self.end_headers()
                self.wfile.write(body)

            def _body(self) -> dict:
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(size) if size else b"{}"
                try:
                    return json.loads(raw.decode("utf-8") or "{}")
                except ValueError:
                    return {}

            def _token(self) -> str:
                value = self.headers.get("Authorization") or ""
                return value[7:].strip() if value[:7].lower() == "bearer " else ""

            def _admin(self) -> bool:
                return self._token() == SERVICE_KEY

            def do_OPTIONS(self) -> None:                       # CORS preflight from the page
                self._send(204)

            def do_GET(self) -> None:
                fake.calls.append("GET " + self.path)
                if fake.mode == "error":
                    self._send(503, {"message": "project paused"})
                    return
                if fake.mode == "down":
                    self.close_connection = True
                    return
                path = urlparse(self.path).path
                if path == "/auth/v1/user":
                    sub = fake.tokens.get(self._token())
                    if not sub or sub not in fake.users:
                        self._send(401, {"message": "invalid claim: missing sub claim"})
                        return
                    user = dict(fake.users[sub])
                    user.pop("password", None)
                    self._send(200, user)
                    return
                if path == "/auth/v1/admin/users":
                    if not self._admin():
                        self._send(401, {"message": "no service role"})
                        return
                    query = parse_qs(urlparse(self.path).query)
                    page = int((query.get("page") or ["1"])[0])
                    per = int((query.get("per_page") or ["200"])[0])
                    users = [{k: v for k, v in u.items() if k != "password"} for u in fake.users.values()]
                    chunk = users[(page - 1) * per: page * per]
                    self._send(200, {"users": chunk, "aud": "authenticated"})
                    return
                self._send(404, {"message": "not found"})

            def do_POST(self) -> None:
                fake.calls.append("POST " + self.path)
                if fake.mode == "error":
                    self._send(503, {"message": "project paused"})
                    return
                if fake.mode == "down":
                    self.close_connection = True
                    return
                path = urlparse(self.path).path
                query = parse_qs(urlparse(self.path).query)
                if path == "/auth/v1/token":
                    fake.token_hits += 1
                    if fake.token_delay:
                        time.sleep(fake.token_delay)
                    grant = (query.get("grant_type") or [""])[0]
                    body = self._body()
                    if grant == "password":
                        wanted = str(body.get("email", "")).strip().lower()
                        user = next((u for u in fake.users.values() if u["email"].lower() == wanted), None)
                        if user is None or user["password"] != body.get("password"):
                            self._send(400, {"code": 400, "error_code": "invalid_credentials",
                                             "msg": "Invalid login credentials"})
                            return
                        if not user.get("email_confirmed_at"):
                            self._send(400, {"code": 400, "error_code": "email_not_confirmed",
                                             "msg": "Email not confirmed"})
                            return
                        self._send(200, fake._issue(user))
                        return
                    if grant == "refresh_token":
                        sub = fake.refresh.get(str(body.get("refresh_token", "")))
                        if not sub or sub not in fake.users:
                            self._send(400, {"code": 400, "error_code": "invalid_grant",
                                             "msg": "Invalid Refresh Token"})
                            return
                        self._send(200, fake._issue(fake.users[sub]))
                        return
                    self._send(400, {"message": "unsupported grant"})
                    return
                if path == "/auth/v1/admin/users":
                    if not self._admin():
                        self._send(401, {"message": "no service role"})
                        return
                    body = self._body()
                    email = str(body.get("email", ""))
                    if any(u["email"].lower() == email.lower() for u in fake.users.values()):
                        self._send(422, {"code": 422, "error_code": "email_exists", "msg": "A user with this email address has already been registered"})
                        return
                    sub = fake.add_user(email, str(body.get("password", "")),
                                        confirmed=bool(body.get("email_confirm")))
                    user = dict(fake.users[sub])
                    user.pop("password", None)
                    self._send(200, user)
                    return
                self._send(404, {"message": "not found"})

            def do_PUT(self) -> None:
                fake.calls.append("PUT " + self.path)
                if fake.mode == "error":
                    self._send(503, {"message": "project paused"})
                    return
                path = urlparse(self.path).path
                if path.startswith("/auth/v1/admin/users/"):
                    if not self._admin():
                        self._send(401, {"message": "no service role"})
                        return
                    sub = path.rsplit("/", 1)[-1]
                    user = fake.users.get(sub)
                    if user is None:
                        self._send(404, {"message": "user not found"})
                        return
                    body = self._body()
                    if body.get("password"):
                        user["password"] = str(body["password"])
                    if body.get("email_confirm"):
                        user["email_confirmed_at"] = "2026-12-14T00:00:00Z"
                    out = dict(user)
                    out.pop("password", None)
                    self._send(200, out)
                    return
                self._send(404, {"message": "not found"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def _issue(self, user: dict) -> dict:
        token = "access-" + uuid.uuid4().hex
        refresh = "refresh-" + uuid.uuid4().hex
        self.tokens[token] = user["id"]
        self.refresh[refresh] = user["id"]
        return {"access_token": token, "refresh_token": refresh, "token_type": "bearer",
                "expires_in": 3600, "expires_at": 4102444800,
                "user": {k: v for k, v in user.items() if k != "password"}}

    @property
    def url(self) -> str:
        assert self._server is not None
        return "http://127.0.0.1:%d" % self._server.server_address[1]

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


if __name__ == "__main__":                                        # manual runs and screenshots
    import sys
    fake = FakeSupabase()
    fake.add_user("driver@example.test", "driver-password-1", sub="00000000-0000-0000-0000-000000000009")
    fake.add_user("staff@example.test", "staff-password-1", sub="00000000-0000-0000-0000-000000000004")
    print(fake.start())
    print("anon key:", ANON_KEY, "service key:", SERVICE_KEY)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        fake.stop()
        sys.exit(0)
