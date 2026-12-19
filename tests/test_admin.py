import base64
import datetime
import http.client
import json
import os
import tempfile
import unittest

from jellysports.jellysports import Collector, build_parser
from jellysports.util import embedcenter as ec
from jellysports.util import proxy as proxy_mod
from jellysports.util.admin import Admin, CSRF_HEADER
from jellysports.util.models import Event
from jellysports.util.telemetry import TELEMETRY
from tests.test_embedcenter import make_index, seg
from tests.test_proxy import FakeChannel, free_port

UTC = datetime.timezone.utc


def basic(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


class AdminTests(unittest.TestCase):
    def start(self, token=None):
        TELEMETRY._requests.clear()  # shared between tests
        self.out = tempfile.TemporaryDirectory()
        self.addCleanup(self.out.cleanup)
        self.port = free_port()
        base = f"http://127.0.0.1:{self.port}"
        self.proxy = proxy_mod.StreamProxy("127.0.0.1", self.port, base)
        self.proxy.start()
        self.addCleanup(self.proxy.stop)
        args = build_parser().parse_args(["-o", self.out.name, "--admin-token", token or ""])
        self.collector = Collector(args, self.proxy, None)
        now = datetime.datetime.now(UTC)
        self.event = Event(key="abc123", title="<b>A at B</b>", sport="Soccer", league="x", kickoff=now,
                           embed_url="https://streamec.st/embed/ch1.php", ready=True)
        self.collector.events["abc123"] = self.event
        index = ec.parse_index(make_index([seg(1), seg(2), seg(3)]))
        self.proxy.register("abc123", FakeChannel(index))
        self.proxy.enable_admin(Admin(self.collector, self.proxy, token))

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, r, data

    def test_state_without_token_from_loopback(self):
        self.start()
        status, _, data = self.call("GET", "/admin/api/state")
        self.assertEqual(status, 200)
        state = json.loads(data)
        self.assertEqual(state["events"][0]["key"], "abc123")
        self.assertEqual(state["config"]["admin_token"], "not set")
        self.assertTrue(state["events"][0]["listed"])

    def test_page_is_served(self):
        self.start()
        status, r, data = self.call("GET", "/admin")
        self.assertEqual(status, 200)
        self.assertIn(b"Jellysports admin", data)
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))

    def test_non_loopback_refused_without_token(self):
        self.start()
        self.proxy._server.admin.token = None
        from jellysports.util import admin
        original = admin.LOOPBACK
        admin.LOOPBACK = set()
        self.addCleanup(setattr, admin, "LOOPBACK", original)
        status, _, _ = self.call("GET", "/admin/api/state")
        self.assertEqual(status, 403)

    def test_token_required(self):
        self.start("s3cret")
        status, r, _ = self.call("GET", "/admin/api/state")
        self.assertEqual(status, 401)
        self.assertIn("Basic", r.getheader("WWW-Authenticate"))
        self.assertEqual(self.call("GET", "/admin")[0], 401)
        self.assertEqual(self.call("GET", "/admin/api/state", headers=basic("me", "nope"))[0], 401)
        self.assertEqual(self.call("GET", "/admin/api/state", headers={"Authorization": "Basic !!!"})[0], 401)
        self.assertEqual(self.call("GET", "/admin/api/state", headers=basic("", "s3cret"))[0], 200)
        self.assertEqual(self.call("GET", "/admin", headers=basic("admin", "s3cret"))[0], 200)

    def test_password_may_contain_colon(self):
        self.start("a:b")
        self.assertEqual(self.call("GET", "/admin/api/state", headers=basic("u", "a:b"))[0], 200)

    def test_action_needs_csrf_header(self):
        self.start()
        body = json.dumps({"action": "recheck", "key": "abc123"})
        self.assertEqual(self.call("POST", "/admin/api/action", body)[0], 403)
        status, _, _ = self.call("POST", "/admin/api/action", body, {CSRF_HEADER: "1"})
        self.assertEqual(status, 200)
        self.assertTrue(self.event.force)

    def test_unknown_action(self):
        self.start()
        status, _, _ = self.call("POST", "/admin/api/action", json.dumps({"action": "nope"}), {CSRF_HEADER: "1"})
        self.assertEqual(status, 400)

    def test_probe_returns_playlist(self):
        self.start()
        self.proxy.channels["abc123"].index = lambda max_age=0: None
        self.proxy.channels["abc123"].describe = lambda: {}
        status, _, data = self.call("POST", "/admin/api/action", json.dumps({"action": "probe", "key": "abc123"}),
                                    {CSRF_HEADER: "1"})
        result = json.loads(data)
        self.assertEqual(status, 200)
        self.assertTrue(result["live"])
        self.assertIn("#EXTINF", result["playlist"])

    def test_requests_and_logs_recorded(self):
        self.start()
        self.call("GET", "/stream/abc123.m3u8")
        self.call("GET", "/stream/ffffffffffff.m3u8")
        state = json.loads(self.call("GET", "/admin/api/state")[2])
        routes = [(r["route"], r["status"]) for r in state["requests"]]
        self.assertIn(("playlist", 200), routes)
        self.assertIn(("playlist", 404), routes)
        self.assertFalse(any(r["path"].startswith("/admin") for r in state["requests"]))
        self.assertTrue(state["proxy"]["viewers"])

    def test_disabled_admin_is_404(self):
        self.start()
        self.proxy.enable_admin(None)
        self.assertEqual(self.call("GET", "/admin")[0], 404)


class TelemetryTests(unittest.TestCase):
    def test_log_ring_is_bounded(self):
        from jellysports.util.telemetry import Telemetry, LOG_SIZE
        t = Telemetry()
        for i in range(LOG_SIZE + 10):
            t.log("+", str(i))
        logs = t.snapshot()["logs"]
        self.assertEqual(len(logs), LOG_SIZE)
        self.assertEqual(logs[-1]["msg"], str(LOG_SIZE + 9))

    def test_purge_drops_old_entries(self):
        from jellysports.util.telemetry import Telemetry
        t = Telemetry()
        t.retention = 3600
        t.log("-", "old")
        t.request("c", "GET", "/x", "other", 404, 0, 1)
        t._logs[0]["t"] -= 7200
        t._requests[0]["t"] -= 7200
        t.log("-", "new")
        self.assertEqual(t.purge(), 2)
        snap = t.snapshot()
        self.assertEqual([l["msg"] for l in snap["logs"]], ["new"])
        self.assertEqual(snap["requests"], [])

    def test_viewers_pruned_without_admin(self):
        from jellysports.util.telemetry import Telemetry
        t = Telemetry()
        for i in range(70):
            t.request("c", "GET", "/s", "playlist", 200, 0, 1, key=f"{i:02x}")
        for key in t._viewers:
            t._viewers[key]["c"] -= 3600
        t.request("c", "GET", "/s", "playlist", 200, 0, 1, key="ff")
        self.assertEqual(list(t._viewers), ["ff"])


class CleanupTests(unittest.TestCase):
    def test_old_images_and_expired_channels_removed(self):
        import time
        from jellysports.jellysports import IMAGE_RETENTION
        port = free_port()
        proxy = proxy_mod.StreamProxy("127.0.0.1", port, f"http://127.0.0.1:{port}")
        with tempfile.TemporaryDirectory() as out:
            args = build_parser().parse_args(["-o", out, "--log-retention", "1"])
            c = Collector(args, proxy, None)
            os.makedirs(c.images)
            now = datetime.datetime.now(UTC)
            old = os.path.join(c.images, "aaaa.jpg")
            kept_event = os.path.join(c.images, "bbbb.jpg")
            fresh = os.path.join(c.images, "cccc.jpg")
            for path in (old, kept_event, fresh):
                open(path, "wb").close()
            stale = time.time() - IMAGE_RETENTION.total_seconds() - 60
            os.utime(old, (stale, stale))
            os.utime(kept_event, (stale, stale))
            c.events["bbbb"] = Event(key="bbbb", title="t", sport="s", league="", kickoff=now,
                                     embed_url="https://streamec.st/embed/ch1.php")
            c.cleanup(now)
            self.assertFalse(os.path.exists(old))
            self.assertTrue(os.path.exists(kept_event))
            self.assertTrue(os.path.exists(fresh))
            self.assertEqual(TELEMETRY.retention, 3600)
            TELEMETRY.retention = 24 * 3600

    def test_expired_event_releases_channel(self):
        port = free_port()
        proxy = proxy_mod.StreamProxy("127.0.0.1", port, f"http://127.0.0.1:{port}")
        with tempfile.TemporaryDirectory() as out:
            c = Collector(build_parser().parse_args(["-o", out]), proxy, None)
            now = datetime.datetime.now(UTC)
            ev = Event(key="abc", title="t", sport="s", league="", kickoff=now - datetime.timedelta(hours=9),
                       embed_url="https://streamec.st/embed/ch1.php")
            c.events["abc"] = ev
            c.channels["abc"] = object()
            proxy.register("abc", c.channels["abc"])
            c.poll(now)
            self.assertNotIn("abc", c.events)
            self.assertNotIn("abc", proxy.channels)


if __name__ == "__main__":
    unittest.main()
