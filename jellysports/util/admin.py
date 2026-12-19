"""
Admin panel: a status page and JSON API served by the stream proxy under /admin.

Access: with an admin token set, requests must carry it as the password of HTTP Basic authentication (any user
name), which browsers prompt for and remember. Without one only
clients on the loopback interface are served, because the proxy normally listens on a network where
the playlist (and with it every stream) is already public but the debugging data is not meant to be.
"""
import datetime
import hashlib
import base64
import binascii
import hmac
import json
import os
import time
from typing import Optional

from .admin_page import PAGE
from .embedcenter import ChannelError, NotLive
from .telemetry import TELEMETRY

CHALLENGE = {"WWW-Authenticate": 'Basic realm="Jellysports admin", charset="UTF-8"'}
CSRF_HEADER = "X-Jellysports-Admin"
LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
MAX_BODY = 4096
UTC = datetime.timezone.utc


def _iso(dt: Optional[datetime.datetime]) -> Optional[str]:
    return dt.isoformat() if dt and dt.year > 1 else None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Admin:
    def __init__(self, collector, proxy, token: Optional[str] = None):
        self.collector = collector
        self.proxy = proxy
        self.token = token or None

    # Access control ----------------------------------------------------------------------------

    def _authorized(self, h) -> bool:
        if not self.token:
            return h.client_address[0] in LOOPBACK
        auth = h.headers.get("Authorization", "")
        if not auth.lower().startswith("basic "):
            return False
        try:
            _, _, password = base64.b64decode(auth[6:].strip(), validate=True).decode("utf-8").partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return False
        if hmac.compare_digest(_digest(password), _digest(self.token)):
            return True
        time.sleep(1)  # slows down guessing
        return False

    def _read_body(self, h) -> bytes:
        try:
            length = int(h.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return h.rfile.read(length) if 0 < length <= MAX_BODY else b""

    # Routing -----------------------------------------------------------------------------------

    def handle(self, h, parts: list, post: bool):
        head = h.command == "HEAD"
        if not self._authorized(h):
            if not self.token:
                return h._send(403, b"The admin panel answers requests from this machine only. Start Jellysports with "
                                    b"--admin-token TOKEN (or JELLYSPORTS_ADMIN_TOKEN) to allow other machines.\n", head=head)
            return h._send(401, b"Sign in with the admin token as the password.\n", head=head, headers=CHALLENGE)
        if parts in ([], [""]) and not post:
            return h._send(200, PAGE.encode(), "text/html; charset=utf-8", head,
                           headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                                    "script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                                    "base-uri 'none'; form-action 'none'"})
        if parts == ["api", "state"] and not post:
            return h.send_json(self.state())
        if parts == ["api", "action"] and post:
            if h.headers.get(CSRF_HEADER) != "1":  # a cross-site form cannot set this header
                return h.send_json({"error": "missing " + CSRF_HEADER}, 403)
            try:
                body = json.loads(self._read_body(h) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return h.send_json({"error": "invalid JSON"}, 400)
            try:
                result = self.action(str(body.get("action", "")), body.get("key"))
            except Exception as e:  # report it to the panel instead of dropping the connection
                return h.send_json({"error": f"{type(e).__name__}: {e}"}, 500)
            return h.send_json(result, 200 if "error" not in result else 400)
        h._send(404, b"Not found\n", head=head)

    # Data --------------------------------------------------------------------------------------

    def state(self) -> dict:
        c = self.collector
        now = datetime.datetime.now(UTC)
        viewers = TELEMETRY.viewers()
        snap = TELEMETRY.snapshot()
        events = []
        for _ in range(3):  # the collector thread may change the dict while it is copied
            try:
                current = list(c.events.values())
                break
            except RuntimeError:
                current = []
        for ev in sorted(current, key=lambda e: (e.kickoff, e.title)):
            channel = self.proxy.channels.get(ev.key)
            events.append({
                "key": ev.key, "title": ev.title, "sport": ev.sport, "league": ev.league,
                "kickoff": _iso(ev.kickoff), "site_live": ev.live, "ready": ev.ready, "was_live": ev.was_live,
                "listed": c._listed(ev, now), "due": c._due(ev, now), "attempts": ev.attempts,
                "checked_at": _iso(ev.checked_at), "status": ev.last_status, "embed_url": ev.embed_url,
                "image": bool(ev.image), "viewers": viewers.get(ev.key, []),
                "stream_url": self.proxy.stream_url(ev.key),
                "channel": channel.describe() if channel is not None and hasattr(channel, "describe") else None,
            })
        files = []
        for name in ("jellysports.m3u", "jellysports.xml"):
            path = os.path.join(c.docs, name)
            try:
                st = os.stat(path)
                files.append({"name": name, "size": st.st_size, "modified": st.st_mtime})
            except OSError:
                files.append({"name": name, "size": None, "modified": None})
        config = {k: v for k, v in vars(c.args).items() if k != "admin_token"}
        config["admin_token"] = "set" if self.token else "not set"
        cache = self.proxy.segments
        return {
            "version": _version(), "now": time.time(), "uptime": snap["uptime"],
            "listing": dict(c.listing_status, last_run=_iso(c.last_listing), site=getattr(c.listing, "site", None)),
            "events": events, "files": files, "listed_keys": list(c.written or ()),
            "config": config, "output": c.output,
            "proxy": {"counters": snap["counters"], "bytes": snap["bytes_served"], "viewers": viewers,
                      "cache": {"size": len(cache), "capacity": cache._size, "hits": cache.hits, "misses": cache.misses}},
            "logs": snap["logs"], "requests": snap["requests"],
        }

    # Actions -----------------------------------------------------------------------------------

    def action(self, name: str, key=None) -> dict:
        c = self.collector
        if name == "refresh_listing":
            c.force_listing = True
            c.wake.set()
            return {"ok": True, "message": "Listing refresh requested"}
        if name == "rewrite":
            c.written = None
            c.wake.set()
            return {"ok": True, "message": "Playlist and guide will be rewritten"}
        if name == "recheck":
            events = list(c.events.values())
            targets = [e for e in events if key in (None, "", e.key)]
            if not targets:
                return {"error": "unknown event"}
            for ev in targets:
                ev.force = True
            c.wake.set()
            return {"ok": True, "message": f"Rechecking {len(targets)} event(s)"}
        if name == "probe":
            channel = self.proxy.channels.get(str(key))
            if channel is None:
                return {"error": "unknown event"}
            try:
                channel.index(max_age=0)
                text = channel.playlist(lambda sid: sid[:60] + ("..." if len(sid) > 60 else ""))
            except NotLive:
                return {"ok": True, "live": False, "message": "Channel is not live (index returned 404)",
                        "channel": channel.describe()}
            except ChannelError as e:
                return {"ok": True, "live": False, "message": f"Failed: {e}", "channel": channel.describe()}
            return {"ok": True, "live": True, "message": "Index and playlist are valid", "playlist": text,
                    "channel": channel.describe()}
        return {"error": f"unknown action {name!r}"}


def _version() -> str:
    from .. import jellysports  # late import: jellysports.py imports this module
    return jellysports.VERSION
