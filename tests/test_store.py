import json
import math
import os
import shutil
import tempfile
import threading
import unittest

from app.store import Store


class TestStore(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "sub", "live.db")
        self.store = Store(self.path)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_wal_and_tables(self):
        mode = self.store._conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")
        names = {r[0] for r in self.store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"readings", "predictions", "events"} <= names)

    def test_reading_roundtrip_nan_to_null(self):
        self.store.insert_reading({"ts": 100.0, "seq": 1, "t": float("nan"), "h": 60.0,
                                   "ldr_raw": 4095, "pir": 0, "ir_raw": 1})
        r = self.store.latest_reading()
        self.assertIsNone(r["t"])
        self.assertEqual((r["h"], r["ldr_raw"], r["source"]), (60.0, 4095, "live"))

    def test_recent_filters_by_time(self):
        now = 10_000.0
        for i, ts in enumerate([now - 1200, now - 300, now - 10]):
            self.store.insert_reading({"ts": ts, "seq": i, "t": 25, "h": 50,
                                       "ldr_raw": 0, "pir": 0, "ir_raw": 0})
        rows = self.store.recent_readings(minutes=15, now=now)
        self.assertEqual([r["seq"] for r in rows], [1, 2])
        self.assertEqual(self.store.latest_reading()["seq"], 2)

    def test_prediction_and_event(self):
        self.store.insert_prediction(50.0, "GERAH", 0.87, {"GERAH": 0.87, "NYAMAN": float("nan")},
                                     "GERAH", {"t_mean": 30.1})
        self.store.insert_event("NO_MODEL", "x", ts=51.0)
        p = self.store.recent_predictions(minutes=1, now=60.0)[0]
        self.assertEqual(p["label"], "GERAH")
        self.assertEqual(json.loads(p["proba_json"]), {"GERAH": 0.87, "NYAMAN": None})
        self.assertEqual(json.loads(p["features_json"]), {"t_mean": 30.1})
        e = self.store.recent_events(minutes=1, now=60.0)[0]
        self.assertEqual((e["kind"], e["detail"]), ("NO_MODEL", "x"))

    def test_reader_sees_writer(self):
        reader = Store(self.path)
        try:
            self.store.insert_reading({"ts": 1.0, "seq": 9, "t": 20, "h": 40,
                                       "ldr_raw": 0, "pir": 1, "ir_raw": 0})
            self.assertEqual(reader.latest_reading()["seq"], 9)
        finally:
            reader.close()

    def test_threaded_writes(self):
        def work(k):
            for i in range(50):
                self.store.insert_event("T", f"{k}-{i}", ts=float(i))
        th = [threading.Thread(target=work, args=(k,)) for k in range(4)]
        for t in th:
            t.start()
        for t in th:
            t.join()
        n = self.store._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        self.assertEqual(n, 200)

    def test_empty(self):
        self.assertIsNone(self.store.latest_reading())
        self.assertEqual(self.store.recent_readings(5), [])
        self.assertFalse(math.isnan(0.0))


if __name__ == "__main__":
    unittest.main()
