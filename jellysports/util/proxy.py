"""
Local HLS proxy for embedcenter streams. Jellyfin/ffmpeg play http://<host>:<port>/stream/<key>.m3u8; the proxy
builds the playlist from the CDN's segment index and serves each image segment decoded to MPEG-TS.

No browser is involved. Upstream is only contacted while a client is requesting.
"""
import collections
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional
from urllib.parse import quote

import requests

from .embedcenter import ChannelError, Channel, NotLive, USER_AGENT, MAX_PNG, decode_segment
from .pretty_print import *
from .telemetry import TELEMETRY

SEGMENT_CACHE_SIZE = 8
KEY_CHARS = set("0123456789abcdef")
DOCUMENTS = {"jellysports.m3u": "audio/x-mpegurl", "jellysports.xml": "application/xml"}


class SegmentCache:
    """Small LRU of decoded segments. Concurrent requests for the same segment share one download+decode."""

    def __init__(self, size: int = SEGMENT_CACHE_SIZE):
        self._size = size
        self._data: "collections.OrderedDict[tuple, bytes]" = collections.OrderedDict()
        self._locks: Dict[tuple, threading.Lock] = {}
        self._guard = threading.Lock()
        self.hits = self.misses = 0

    def __len__(self):
        return len(self._data)

    def get(self, key: tuple, loader) -> bytes:
        with self._guard:
            if key in self._data:
                self._data.move_to_end(key)
                self.hits += 1
                return self._data[key]
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            with self._guard:
                if key in self._data:
                    self.hits += 1
                    return self._data[key]
                self.misses += 1
            value = loader()
            with self._guard:
                self._data[key] = value
                while len(self._data) > self._size:
                    self._data.popitem(last=False)
                self._locks.pop(key, None)
            return value


def download_segment(url: str, session: requests.Session) -> bytes:
    resp = session.get(url, timeout=(5, 20), stream=True)
    resp.raise_for_status()
    data = resp.raw.read(MAX_PNG + 1, decode_content=True)
    if len(data) > MAX_PNG:
        raise ValueError("Segment image too large")
    return data


class _Handler(BaseHTTPRequestHandler):
    server_version = "jellysports-proxy"

    def log_message(self, fmt, *args):
        pind2(fmt % args, colours.OKCYAN, otype.DEBUG)

    def _send(self, status: int, body: bytes = b"", content_type: str = "text/plain", head: bool = False,
              headers: Optional[dict] = None):
        self._status, self._size = status, 0 if head else len(body)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._route(head=True)

    def do_GET(self):
        self._route(head=False)

    def do_POST(self):
        self._route(head=False, post=True)

    def _route(self, head: bool, post: bool = False):
        started = time.monotonic()
        self._status, self._size, self._kind, self._key = 0, 0, "other", None
        path = self.path.split("?", 1)[0]
        try:
            self._dispatch(path, head, post)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            # Admin traffic is not recorded: the panel polls every few seconds and would drown the real requests.
            if self._kind != "admin":
                TELEMETRY.request(self.client_address[0], self.command, path, self._kind, self._status, self._size,
                                  (time.monotonic() - started) * 1000, self._key)

    def _dispatch(self, path: str, head: bool, post: bool):
        parts = path.strip("/").split("/")
        if parts[0] == "admin" and self.server.admin is not None:
            self._kind = "admin"
            return self.server.admin.handle(self, parts[1:], post)
        if post:
            return self._send(405, b"Method not allowed\n", head=head)
        if len(parts) == 2 and parts[0] == "stream" and parts[1].endswith(".m3u8"):
            self._kind, self._key = "playlist", parts[1][:-5]
            return self._playlist(parts[1][:-5], head)
        if len(parts) == 3 and parts[0] == "seg":
            self._kind, self._key = "segment", parts[1]
            return self._segment(parts[1], parts[2], head)
        if len(parts) == 1 and parts[0] in DOCUMENTS:
            self._kind = "document"
            return self._file(self.server.docs_dir, parts[0], DOCUMENTS[parts[0]], head)
        if len(parts) == 2 and parts[0] == "images" and parts[1].endswith(".jpg") and set(parts[1][:-4]) <= KEY_CHARS:
            self._kind = "image"
            return self._file(self.server.images_dir, parts[1], "image/jpeg", head)
        self._send(404, b"Not found\n", head=head)

    def send_json(self, value, status: int = 200):
        self._send(status, json.dumps(value).encode(), "application/json")

    def _file(self, directory: Optional[str], name: str, content_type: str, head: bool):
        if not directory:
            return self._send(404, b"Not found\n", head=head)
        try:
            with open(os.path.join(directory, name), "rb") as f:
                body = f.read()
        except OSError:
            return self._send(404, b"Not found\n", head=head)
        self._send(200, body, content_type, head)

    def _channel(self, key: str) -> Optional[Channel]:
        return self.server.channels.get(key) if set(key) <= KEY_CHARS else None

    def _playlist(self, key: str, head: bool):
        channel = self._channel(key)
        if channel is None:
            return self._send(404, b"Unknown stream\n", head=head)
        base = self.server.public_url
        try:
            text = channel.playlist(lambda sid: f"{base}/seg/{key}/{quote(sid, safe='%')}")
        except NotLive:
            return self._send(404, b"Not live\n", head=head)
        except ChannelError as e:
            p(f"Playlist unavailable for {key}: {e}", colours.WARNING, otype.DEBUG)
            return self._send(503, b"Playlist unavailable\n", head=head)
        self._send(200, text.encode(), "application/vnd.apple.mpegurl", head)

    def _segment(self, key: str, segment_id: str, head: bool):
        channel = self._channel(key)
        if channel is None:
            return self._send(404, b"Unknown stream\n", head=head)
        url = channel.segment_url(segment_id)
        if url is None:
            return self._send(404, b"Segment expired\n", head=head)
        try:
            ts = self.server.segments.get(
                (key, segment_id),
                lambda: decode_segment(download_segment(url, self.server.session)),
            )
        except (requests.RequestException, ValueError, OSError) as e:
            p(f"Segment {segment_id} failed: {e}", colours.WARNING, otype.DEBUG)
            return self._send(502, b"Segment unavailable\n", head=head)
        self._send(200, ts, "video/mp2t", head)


class StreamProxy:
    def __init__(self, host: str, port: int, public_url: str, docs_dir: Optional[str] = None,
                 images_dir: Optional[str] = None):
        self.public_url = public_url.rstrip("/")
        self._server = ThreadingHTTPServer((host, port), _Handler)
        self._server.daemon_threads = True
        self._server.channels = {}
        self._server.segments = SegmentCache()
        self._server.public_url = self.public_url
        self._server.docs_dir = docs_dir
        self._server.images_dir = images_dir
        self._server.admin = None  # set with StreamProxy.enable_admin
        self._server.session = requests.Session()
        self._server.session.headers["User-Agent"] = USER_AGENT
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._server.shutdown()
        self._server.server_close()

    def enable_admin(self, admin) -> None:
        self._server.admin = admin

    @property
    def channels(self) -> Dict[str, Channel]:
        return self._server.channels

    @property
    def segments(self) -> SegmentCache:
        return self._server.segments

    def register(self, key: str, channel: Channel) -> str:
        """Serve a channel and return the playlist URL for players."""
        self._server.channels[key] = channel
        return self.stream_url(key)

    def unregister(self, key: str) -> None:
        """Stop serving a channel (its event is gone) so its state can be freed."""
        self._server.channels.pop(key, None)

    def document_url(self, name: str) -> str:
        return f"{self.public_url}/{name}"

    def image_url(self, path: str) -> str:
        return f"{self.public_url}/images/{os.path.basename(path)}"

    def stream_url(self, key: str) -> str:
        return f"{self.public_url}/stream/{key}.m3u8"
