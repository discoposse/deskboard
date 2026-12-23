#!/usr/bin/env python3
"""Tests for fleet status, waiting acks, and the Grokky override."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FRESH = ("widgets", "deskboard_config", "fetches", "serve", "tiles", "fleet", "flashes")


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        os.environ["DESKBOARD_WIDGETS"] = str(self.dir / "widgets.json")
        os.environ["DESKBOARD_CONFIG"] = str(self.dir / "config.json")
        os.environ["DESKBOARD_FLEET"] = str(self.dir / "fleet.json")
        for name in list(sys.modules):
            if name in FRESH:
                del sys.modules[name]
        import fleet
        import widgets

        self.fleet = fleet
        self.w = widgets

    def tearDown(self):
        self.tmp.cleanup()
        for key in ("DESKBOARD_WIDGETS", "DESKBOARD_CONFIG", "DESKBOARD_FLEET"):
            os.environ.pop(key, None)

    def test_classify_needs_you_before_error_words(self):
        self.assertEqual(self.fleet.classify("PR 12 needs a look"), "needs_you")
        self.assertEqual(self.fleet.classify("backup failed, disk full"), "error")
        self.assertEqual(self.fleet.classify("starting nightly backup"), "working")
        self.assertEqual(self.fleet.classify("inbox watch, nothing new"), "idle")
        self.assertEqual(self.fleet.classify("roundup posted, 8 items"), "done")
        self.assertEqual(self.fleet.classify("anything", "needs_you"), "needs_you")

    def test_record_keeps_latest_line_per_bot(self):
        self.fleet.record("Scout", "starting draft")
        snap = self.fleet.record("Scout", "Draft needs a look")
        self.assertEqual(len(snap["bots"]), 1)
        self.assertEqual(snap["bots"][0]["text"], "Draft needs a look")
        self.assertEqual(snap["waiting"][0]["source"], "Scout")
        self.assertEqual(snap["grokky"]["face"], "waiting_on_you")
        self.assertEqual(snap["grokky"]["line"], "1 thing needs you")

    def test_ack_clears_waiting_and_new_post_unacks(self):
        self.fleet.record("Scout", "Draft needs a look", "needs_you")
        snap = self.fleet.ack("Scout")
        self.assertEqual(snap["waiting"], [])
        self.assertEqual(snap["grokky"]["face"], "idle")
        snap = self.fleet.record("Scout", "Still needs a look", "needs_you")
        self.assertEqual(len(snap["waiting"]), 1)

    def test_grokky_override_and_clear(self):
        self.fleet.record("Cue", "Recording in progress", "working")
        snap = self.fleet.set_grokky(face="waiting_on_you", line="2 things need you")
        self.assertEqual(snap["grokky"]["face"], "waiting_on_you")
        self.assertEqual(snap["grokky"]["line"], "2 things need you")
        snap = self.fleet.set_grokky(clear=True)
        self.assertEqual(snap["grokky"]["face"], "working")
        self.assertIsNone(snap["grokky"]["override_face"])

    def test_post_to_list_also_records_fleet(self):
        self.w.create_widget({"type": "list", "id": "botstatus", "title": "Bots", "items": ["Waiting"], "managed_by": "bots"})
        self.w.post_line("botstatus", {"source": "Scout", "text": "Draft needs a look", "state": "needs_you"})
        snap = self.fleet.read()
        self.assertEqual(snap["waiting"][0]["source"], "Scout")

    def test_default_layout_has_waiting_next_and_grokky(self):
        types = {item["type"] for item in self.w.list_widgets()}
        self.assertIn("waiting", types)
        self.assertIn("fleet", types)
        self.assertIn("grokky", types)
        self.assertIn("calendar", types)
        ids = [item["id"] for item in self.w.list_widgets()]
        self.assertEqual(ids[0], "waiting")

    def test_calendar_accepts_local_media_ics(self):
        widget = self.w.update_widget("next", {"url": "/media/sample-meetings.ics", "limit": 2})
        self.assertEqual(widget["url"], "/media/sample-meetings.ics")

    def test_post_to_waiting_tile_records_fleet(self):
        self.w.post_line("waiting", {"source": "Scribe", "text": "Outline ready for review"})
        self.assertEqual(self.fleet.read()["waiting"][0]["source"], "Scribe")


class FleetHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        os.environ["DESKBOARD_WIDGETS"] = str(self.dir / "widgets.json")
        os.environ["DESKBOARD_CONFIG"] = str(self.dir / "config.json")
        os.environ["DESKBOARD_FLEET"] = str(self.dir / "fleet.json")
        os.environ["DESKBOARD_HOSTNAME"] = "deskboard"
        for name in list(sys.modules):
            if name in FRESH:
                del sys.modules[name]
        import serve
        import threading

        self.server = serve.Server4(("127.0.0.1", 0), serve.Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()
        for key in ("DESKBOARD_WIDGETS", "DESKBOARD_CONFIG", "DESKBOARD_FLEET", "DESKBOARD_HOSTNAME"):
            os.environ.pop(key, None)

    def call(self, method, path, body=None):
        import urllib.request

        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req) as res:
            raw = res.read()
            return res.status, json.loads(raw.decode()) if raw else None

    def test_fleet_routes(self):
        code, payload = self.call("POST", "/api/fleet", {"source": "Scout", "text": "Draft needs a look"})
        self.assertEqual(code, 200)
        self.assertEqual(payload["waiting"][0]["source"], "Scout")
        code, payload = self.call("POST", "/api/grokky", {"face": "idle", "line": "All quiet"})
        self.assertEqual(payload["grokky"]["face"], "idle")
        self.assertEqual(payload["grokky"]["line"], "All quiet")
        code, payload = self.call("POST", "/api/fleet/ack", {"source": "Scout"})
        self.assertEqual(payload["waiting"], [])
        code, payload = self.call("GET", "/api/fleet")
        self.assertEqual(code, 200)
        self.assertIn("bots", payload)


if __name__ == "__main__":
    unittest.main()
