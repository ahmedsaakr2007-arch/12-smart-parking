"""Sign-in: who a request is, decided by the Supabase project and by this app's own users table.

Three things live here and nothing else:

1. ``load_config`` reads the project URL and the public anon key from the
   environment, or from an untracked ``parksense.env`` file next to the database.
   With neither, the app still runs: it just cannot sign anyone in, and the page
   says so instead of pretending.
2. ``Sessions`` asks the project whether an access token is valid (one HTTPS call
   to ``/auth/v1/user`` with the public key), maps the answer to a row in this
   app's ``users`` table through ``users.auth_uid``, and remembers the answer for
   a few minutes so a page that calls forty endpoints does not call the project
   forty times.
3. The status it returns, which is what the API turns into a refusal. Only an
   explicit answer from the project is a sign-in failure; a project that cannot
   answer at all is ``unavailable``, which is a different thing and is shown
   differently, because it must never read as a wrong password.

No privileged key is used or needed here. The service-role key belongs to
``tools/provision_accounts.py``, which the owner runs by hand, on his machine.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from collections import namedtuple
from dataclasses import dataclass

ENV_URL = "PS_SUPABASE_URL"
ENV_KEY = "PS_SUPABASE_ANON_KEY"
ENV_FILE = "parksense.env"

OK = "ok"
NO_SESSION = "no_session"
UNBOUND = "unbound"
BLOCKED = "blocked"
UNAVAILABLE = "unavailable"

USER_COLUMNS = "id, name, email, role, title, wallet, tier, blocked"


class Unavailable(Exception):
    """The project could not answer: paused, offline, rate limited or broken."""


@dataclass(frozen=True)
class Config:
    """Where the project is and the public key that is allowed to ask it questions."""

    url: str
    anon_key: str

    @property
    def origin(self) -> str:
        """The scheme and host of the project, for the page's Content-Security-Policy."""
        parts = urllib.request.urlparse(self.url)
        if not parts.scheme or not parts.netloc:
            return ""
        return "%s://%s" % (parts.scheme, parts.netloc)


Identity = namedtuple("Identity", "status user")
"""The answer for one request: a status, and the app's users row when the status is ok."""


def read_env_file(path: str) -> dict[str, str]:
    """KEY=VALUE lines, ``#`` comments, blank lines ignored. Anything else is skipped."""
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, _, value = line.partition("=")
                out[name.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        return {}
    return out


def load_config(db_path: str | None = None) -> Config | None:
    """The project settings, from the environment first, then from ``parksense.env``.

    Returns None when either value is missing, which is the normal state of a fresh
    clone: no key is ever committed, so the app has to be told where its project is.
    """
    url = (os.environ.get(ENV_URL) or "").strip()
    key = (os.environ.get(ENV_KEY) or "").strip()
    if not (url and key):
        here = os.path.dirname(os.path.abspath(db_path)) if db_path else os.getcwd()
        values = read_env_file(os.path.join(here, ENV_FILE))
        url = url or values.get(ENV_URL, "").strip()
        key = key or values.get(ENV_KEY, "").strip()
    if not (url and key):
        return None
    return Config(url=url.rstrip("/"), anon_key=key)


def _get(config: Config, path: str, headers: dict[str, str], timeout: float) -> tuple[int, dict]:
    """One HTTPS call to the project. A 4xx is an answer; anything else is an outage."""
    request = urllib.request.Request(config.url + path, method="GET")
    request.add_header("apikey", config.anon_key)
    request.add_header("Accept", "application/json")
    for name, value in headers.items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
            return int(response.status), json.loads(body or "{}")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8", "replace") or "{}")
        except (ValueError, OSError):
            payload = {}
        if exc.code >= 500 or exc.code == 429:
            raise Unavailable("the project answered %d" % exc.code) from exc
        return int(exc.code), payload if isinstance(payload, dict) else {}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Unavailable(str(exc)) from exc


class Sessions:
    """Validated tokens, kept for a few minutes, mapped to this app's users."""

    ttl_seconds = 600.0
    max_entries = 256

    def __init__(self, db, config: Config | None, timeout: float = 10.0, clock=time.monotonic):
        self.db = db
        self.config = config
        self.timeout = timeout
        self.clock = clock
        self._cache: dict[str, tuple[float, int]] = {}

    # ------------------------------------------------------------ the page
    def page_config(self) -> dict[str, str] | None:
        """What the page needs to talk to the project's auth endpoints, or None."""
        if self.config is None:
            return None
        return {"url": self.config.url, "anonKey": self.config.anon_key}

    # ------------------------------------------------------------ one request
    def identity(self, token: str | None) -> Identity:
        token = (token or "").strip()
        if not token:
            return Identity(NO_SESSION, None)
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        hit = self._cache.get(key)
        if hit is not None and hit[0] > self.clock():
            return self._status(self._row_by_id(hit[1]))
        if self.config is None:
            return Identity(UNAVAILABLE, None)
        try:
            user = self._who(token)
        except Unavailable:
            return Identity(UNAVAILABLE, None)
        if user is None:
            return Identity(NO_SESSION, None)
        row = self._row_by_auth_uid(str(user.get("id") or ""))
        identity = self._status(row)
        if identity.status == OK:
            self._remember(key, int(row["id"]))
        return identity

    def forget(self, token: str | None) -> None:
        """Drop one session, used on sign-out."""
        token = (token or "").strip()
        if token:
            self._cache.pop(hashlib.sha256(token.encode("utf-8")).hexdigest(), None)

    # ------------------------------------------------------------ internals
    def _who(self, token: str) -> dict | None:
        """The project's own answer for this token: its user, or None when it is not valid."""
        assert self.config is not None
        status, payload = _get(self.config, "/auth/v1/user", {"Authorization": "Bearer " + token}, self.timeout)
        if status == 200:
            return payload if isinstance(payload, dict) else None
        if status in (401, 403):
            return None
        raise Unavailable("the project answered %d for this token" % status)

    def _row_by_auth_uid(self, auth_uid: str) -> dict | None:
        if not auth_uid:
            return None
        return self.db.row("SELECT " + USER_COLUMNS + " FROM users WHERE auth_uid = ?", [auth_uid])

    def _row_by_id(self, user_id: int) -> dict | None:
        return self.db.row("SELECT " + USER_COLUMNS + " FROM users WHERE id = ?", [user_id])

    @staticmethod
    def _status(row: dict | None) -> Identity:
        if row is None:
            return Identity(UNBOUND, None)
        if int(row.get("blocked") or 0):
            return Identity(BLOCKED, row)
        return Identity(OK, row)

    def _remember(self, key: str, user_id: int) -> None:
        if len(self._cache) >= self.max_entries:
            self._cache.clear()
        self._cache[key] = (self.clock() + self.ttl_seconds, user_id)
