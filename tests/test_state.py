import datetime
import json
import os
import tempfile
import unittest

from jellysports.jellysports import Collector, KEEP_AFTER_KICKOFF, build_parser
from jellysports.util.models import Event

NOW = datetime.datetime(2026, 11, 5, 18, tzinfo=datetime.timezone.utc)


class _Proxy:
    def __init__(self):
        self.registered = {}

    def register(self, key, channel):
        self.registered[key] = channel

    def unregister(self, key):
        self.registered.pop(key, None)


def _event(key, kickoff):
    return Event(key=key, title="A at B", sport="Hockey", league="nhl", kickoff=kickoff,
                 embed_url="https://streamec.st/embed/ch1.php", home="B", away="A", home_badge="h", away_badge="a")


class StateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = self._tmp.name

    def _collector(self, *extra):
        return Collector(build_parser().parse_args(["-o", self.out, *extra]), _Proxy(), None)

    def test_events_survive_restart(self):
        first = self._collector()
        first.events["abc"] = _event("abc", NOW + datetime.timedelta(hours=3))
        first.save_state()

        second = self._collector()
        second.load_state(NOW)
        self.assertIn("abc", second.proxy.registered)
        self.assertIn("abc", second.channels)
        ev = second.events["abc"]
        self.assertEqual((ev.title, ev.kickoff, ev.home, ev.away_badge), ("A at B", NOW + datetime.timedelta(hours=3), "B", "a"))
        self.assertFalse(ev.ready)

    def test_expired_events_are_not_restored(self):
        first = self._collector()
        first.events["old"] = _event("old", NOW - KEEP_AFTER_KICKOFF - datetime.timedelta(minutes=1))
        first.events["new"] = _event("new", NOW)
        first.save_state()

        second = self._collector()
        second.load_state(NOW)
        self.assertEqual(list(second.events), ["new"])

    def test_missing_or_corrupt_state_is_ignored(self):
        c = self._collector()
        c.load_state(NOW)
        self.assertEqual(c.events, {})
        with open(c.state_path, "w", encoding="utf-8") as f:
            f.write("{not json")
        c.load_state(NOW)
        self.assertEqual(c.events, {})

    def test_bad_entries_are_skipped(self):
        c = self._collector()
        good = {"key": "ok", "title": "t", "sport": "s", "league": "", "kickoff": NOW.isoformat(),
                "embed_url": "https://streamec.st/embed/ch1.php"}
        bad_url = dict(good, key="bad", embed_url="https://example.com/x")
        bad_time = dict(good, key="time", kickoff="yesterday")
        with open(c.state_path, "w", encoding="utf-8") as f:
            json.dump([good, bad_url, bad_time, {"key": "partial"}, "junk"], f)
        c.load_state(NOW)
        self.assertEqual(list(c.events), ["ok"])

    def test_once_mode_does_not_write_state(self):
        c = self._collector("--once")
        c.events["abc"] = _event("abc", NOW)
        c.save_state()
        self.assertFalse(os.path.exists(c.state_path))


if __name__ == "__main__":
    unittest.main()
