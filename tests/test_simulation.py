"""Unit test app/simulation.py (memakai fixture, bukan dataset)."""
import math
import tempfile
import unittest
from pathlib import Path

from app.simulation import STATUS_NO_DATA, SimulationSource, load_raw_csv

FIXTURE = Path(__file__).parent / "fixtures" / "mini_session.csv"


class TestSimulation(unittest.TestCase):
    def test_no_csv_no_data(self):
        with tempfile.TemporaryDirectory() as d:
            src = SimulationSource.from_dir(d)
            self.assertEqual(src.status, STATUS_NO_DATA)
            self.assertFalse(src.available)
            self.assertIsNone(src.next_sample())
            self.assertEqual(src.advance(100.0), [])
        self.assertEqual(SimulationSource.from_dir("tidak/ada").status, STATUS_NO_DATA)

    def test_load_csv(self):
        rows = load_raw_csv(FIXTURE)
        self.assertEqual(len(rows), 30)
        self.assertTrue(math.isnan(rows[7]["t"]))
        self.assertEqual(rows[0]["ldr_raw"], 4095)
        self.assertEqual(set(rows[0]) >= {"ts", "seq", "t", "h", "ldr_raw", "pir", "ir_raw"}, True)

    def test_replay_and_loop(self):
        src = SimulationSource([FIXTURE], start_ts=0.0)
        first = src.next_sample()
        self.assertTrue(first["new_session"])
        self.assertEqual(first["ts"], 0.0)
        rest = [src.next_sample() for _ in range(30)]
        self.assertEqual(src.loops, 1)
        self.assertTrue(rest[-1]["new_session"])  # sampel ke-31 = awal loop berikutnya
        ts = [first["ts"]] + [s["ts"] for s in rest]
        self.assertTrue(all(b > a for a, b in zip(ts, ts[1:])))  # monotonic

    def test_advance_speed(self):
        src = SimulationSource([FIXTURE], speed=2.0, start_ts=0.0)
        self.assertEqual(len(src.advance(5.0)), 11)  # sampel ts 0..10 (10 s simulasi + sampel awal)


if __name__ == "__main__":
    unittest.main()
