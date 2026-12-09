"""Unit test app/features.py (tanpa hardware)."""
import math
import unittest
from pathlib import Path

from app import features as F
from app.features import (FEATURE_NAMES, HOP_S, WINDOW_S, WindowFeaturizer,
                          featurize_samples, heat_index, ir_obj, ldr_dark)

FIXTURE = Path(__file__).parent / "fixtures" / "mini_session.csv"


def f2c(x):
    return (x - 32.0) * 5.0 / 9.0


def mk(ts, t=28.0, h=70.0, ldr=0, pir=0, ir=1):
    return {"ts": float(ts), "seq": int(ts), "t": t, "h": h, "ldr_raw": ldr, "pir": pir, "ir_raw": ir}


class TestNormalize(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(WINDOW_S, 15)
        self.assertEqual(HOP_S, 3)
        self.assertEqual(FEATURE_NAMES, (
            "t_mean", "h_mean", "t_slope", "h_slope", "heat_index", "ldr_dark_ratio",
            "pir_ratio", "pir_edges", "secs_since_motion", "ir_ratio", "ir_edges"))

    def test_ldr_dark(self):
        self.assertEqual(ldr_dark(4095), 1)
        self.assertEqual(ldr_dark(2048), 1)
        self.assertEqual(ldr_dark(0), 0)
        self.assertEqual(ldr_dark("4095"), 1)

    def test_ir_obj_active_low(self):
        self.assertTrue(F.IR_ACTIVE_LOW)
        self.assertEqual(ir_obj(0), 1)
        self.assertEqual(ir_obj(1), 0)


class TestHeatIndex(unittest.TestCase):
    # Nilai referensi tabel heat index NOAA (°F), toleransi 1 °F
    def test_noaa_table(self):
        for t_f, rh, hi_f in [(90, 50, 95), (86, 90, 105), (100, 40, 109), (80, 40, 80)]:
            hi = heat_index(f2c(t_f), rh) * 9 / 5 + 32
            self.assertAlmostEqual(hi, hi_f, delta=1.0, msg=f"T={t_f}F RH={rh}")

    def test_below_threshold_uses_steadman(self):
        t_f, rh = 70.0, 50.0
        expect = 0.5 * (t_f + 61.0 + (t_f - 68.0) * 1.2 + rh * 0.094)
        self.assertAlmostEqual(heat_index(f2c(t_f), rh), f2c(expect), places=6)

    def test_nan(self):
        self.assertTrue(math.isnan(heat_index(float("nan"), 50)))


class TestFeaturizer(unittest.TestCase):
    def test_first_emit_and_hop(self):
        fz = WindowFeaturizer()
        emits = [i for i in range(30) if fz.push(mk(i)) is not None]
        self.assertEqual(emits[0], WINDOW_S - 1)
        self.assertEqual(emits[:4], [14, 17, 20, 23])

    def test_ratio_and_edges(self):
        # pir: 0 1 1 0 1 0 ... ; ir_raw active-low
        pir = [0, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        ir_raw = [1, 0, 0, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1]
        ldr = [4095] * 5 + [0] * 10
        samples = [mk(i, ldr=ldr[i], pir=pir[i], ir=ir_raw[i]) for i in range(15)]
        feats = featurize_samples(samples)
        self.assertEqual(len(feats), 1)
        f = feats[0]
        self.assertAlmostEqual(f["pir_ratio"], 3 / 15)
        self.assertEqual(f["pir_edges"], 2)
        self.assertAlmostEqual(f["ir_ratio"], 3 / 15)
        self.assertEqual(f["ir_edges"], 4)  # 1->0,0->1,1->0,0->1
        self.assertAlmostEqual(f["ldr_dark_ratio"], 5 / 15)
        self.assertEqual(f["secs_since_motion"], 10.0)  # gerak terakhir ts=4, window akhir ts=14
        self.assertEqual(f["n_samples"], 15)

    def test_slope_per_minute(self):
        samples = [mk(i, t=25.0 + 0.1 * i) for i in range(15)]  # 0.1 °C/s = 6 °C/menit
        f = featurize_samples(samples)[0]
        self.assertAlmostEqual(f["t_slope"], 6.0, places=6)
        self.assertAlmostEqual(f["h_slope"], 0.0, places=6)

    def test_secs_since_motion_across_windows(self):
        # cap eksplisit 600 agar mekanisme state lintas window teruji tanpa terpotong cap default
        fz = WindowFeaturizer(since_motion_cap=600.0)
        out = []
        for i in range(60):
            f = fz.push(mk(i, pir=1 if i == 2 else 0))
            if f:
                out.append(f)
        # window pertama berakhir ts=14 -> 12 s sejak gerak; window jauh sesudahnya tetap dihitung
        self.assertEqual(out[0]["secs_since_motion"], 12.0)
        self.assertEqual(out[-1]["pir_ratio"], 0.0)
        self.assertEqual(out[-1]["secs_since_motion"], out[-1]["ts_end"] - 2)

    def test_secs_since_motion_initial_and_cap(self):
        from app.features import SINCE_MOTION_CAP

        f = featurize_samples([mk(i) for i in range(15)])[0]
        self.assertEqual(f["secs_since_motion"], SINCE_MOTION_CAP)
        samples = [mk(0, pir=1)] + [mk(i) for i in range(1, 700)]
        self.assertEqual(featurize_samples(samples)[-1]["secs_since_motion"], SINCE_MOTION_CAP)

    def test_since_motion_cap_override(self):
        samples = [mk(0, pir=1)] + [mk(i) for i in range(1, 700)]
        self.assertEqual(featurize_samples(samples, since_motion_cap=600.0)[-1]["secs_since_motion"], 600.0)
        self.assertEqual(featurize_samples(samples, since_motion_cap=30.0)[-1]["secs_since_motion"], 30.0)
        f = featurize_samples([mk(i) for i in range(15)], since_motion_cap=45.0)[0]
        self.assertEqual(f["secs_since_motion"], 45.0)  # awal sesi = cap
        fz = WindowFeaturizer(since_motion_cap=30.0)
        out = [x for x in (fz.push(s) for s in samples) if x is not None]
        self.assertEqual(out[-1]["secs_since_motion"], 30.0)

    def test_nan_skipped(self):
        samples = [mk(i, t=float("nan") if i % 2 else 30.0) for i in range(15)]
        f = featurize_samples(samples)[0]
        self.assertAlmostEqual(f["t_mean"], 30.0)
        self.assertFalse(math.isnan(f["heat_index"]))

    def test_all_nan_thermal(self):
        samples = [mk(i, t=float("nan"), h=float("nan")) for i in range(15)]
        f = featurize_samples(samples)[0]
        for k in ("t_mean", "h_mean", "t_slope", "h_slope", "heat_index"):
            self.assertTrue(math.isnan(f[k]), k)
        self.assertFalse(math.isnan(f["pir_ratio"]))

    def test_push_equals_featurize_samples(self):
        from app.simulation import load_raw_csv

        samples = load_raw_csv(FIXTURE)
        batch = featurize_samples(samples)
        fz = WindowFeaturizer()
        stream = [f for f in (fz.push(s) for s in samples) if f is not None]
        self.assertGreater(len(batch), 1)
        self.assertEqual(len(batch), len(stream))
        for a, b in zip(batch, stream):
            for k in a:
                va, vb = a[k], b[k]
                if isinstance(va, float) and math.isnan(va):
                    self.assertTrue(math.isnan(vb))
                else:
                    self.assertEqual(va, vb, k)

    def test_jitter_and_backwards_reset(self):
        fz = WindowFeaturizer()
        ts = [i * 1.02 for i in range(20)]
        n = sum(fz.push(mk(t)) is not None for t in ts)
        self.assertGreaterEqual(n, 1)
        self.assertIsNone(fz.push(mk(0.0)))  # ts mundur -> reset, window belum penuh


if __name__ == "__main__":
    unittest.main()
