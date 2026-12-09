"""Unit test ringan ml/train.py (cleaning, parsing, pemilihan model). Tidak melatih model penuh."""
import importlib.util
import math
import unittest

HAS_ML = all(importlib.util.find_spec(m) for m in ("sklearn", "pandas", "matplotlib", "joblib"))


def _raw(n=100, label="NYAMAN"):
    import pandas as pd

    return pd.DataFrame({
        "ts_pc": [1000.0 + i for i in range(n)],
        "session_id": f"S01_{label}_20261204-1137",
        "label": label,
        "seq": list(range(n)),
        "ms": [i * 1000 for i in range(n)],
        "t": 28.0, "h": 50.0, "ldr_raw": 0, "pir": 1, "ir_raw": 0,
    })


@unittest.skipUnless(HAS_ML, "paket ML tidak terpasang")
class TestTrain(unittest.TestCase):
    def test_parse_session_id(self):
        from ml.train import parse_session_id

        info = parse_session_id("S03_GERAH_20261204-1753")
        self.assertEqual((info["num"], info["label"], info["hhmm"]), (3, "GERAH", "1753"))
        with self.assertRaises(ValueError):
            parse_session_id("bukan_sesi")

    def test_clean_dedup_range_trim(self):
        import pandas as pd
        from ml.train import clean_session

        df = _raw(100)
        df.loc[10, "t"] = 99.0  # error sensor -> NaN
        df = pd.concat([df, df.iloc[[5]]], ignore_index=True)  # duplikat seq
        d, st = clean_session(df, "NYAMAN", trim_s=30.0)
        self.assertEqual(st["drop_duplicate"], 1)
        self.assertEqual(st["th_out_of_range_to_nan"], 1)
        self.assertEqual(st["rows_clean"], 40)  # ts 30..69 inklusif
        self.assertGreaterEqual(d["ts"].min(), 1030.0)

    def test_clock_step_back_uses_device_ms(self):
        from ml.train import clean_session

        df = _raw(10)
        df.loc[5:, "ts_pc"] -= 1.6  # jam PC mundur 0.6 s (NTP)
        d, st = clean_session(df, "NYAMAN", trim_s=0.0)
        self.assertEqual(st["ts_pc_backward_steps"], 1)
        self.assertEqual(st["time_source"], "ms_device")
        self.assertTrue((d["ts"].diff().dropna() == 1.0).all())
        self.assertEqual(d["seq"].tolist(), list(range(10)))

    def test_label_mismatch_dropped(self):
        from ml.train import clean_session

        df = _raw(10)
        df.loc[0, "label"] = "GERAH"
        _, st = clean_session(df, "NYAMAN", trim_s=0.0)
        self.assertEqual(st["drop_label_mismatch"], 1)

    def test_select_best_tie_rule(self):
        from ml.train import select_best

        def r(f1, sd):
            return {"mean": {"f1_macro": f1}, "std": {"f1_macro": sd}}

        best, _ = select_best({"DecisionTree": r(0.99, 0.01), "RandomForest": r(0.988, 0.01),
                               "KNN": r(0.95, 0.0)})
        self.assertEqual(best, "RandomForest")  # seri -> preferensi
        best, _ = select_best({"DecisionTree": r(0.99, 0.0), "RandomForest": r(0.99, 0.1)})
        self.assertEqual(best, "DecisionTree")  # seri F1 -> std terkecil

    def test_featurize_session_columns(self):
        from app.features import FEATURE_NAMES
        from ml.train import clean_session, featurize_session

        d, _ = clean_session(_raw(60), "NYAMAN", trim_s=0.0)
        fw = featurize_session(d, "S01_NYAMAN_20261204-1137")
        self.assertEqual(list(fw.columns), ["session_id", "session_num", "label"] + list(FEATURE_NAMES) + ["ts_end"])
        self.assertTrue(len(fw) > 0)
        self.assertFalse(math.isnan(fw["t_mean"].iloc[0]))


@unittest.skipUnless(HAS_ML, "paket ML tidak terpasang")
class TestFeatureSelection(unittest.TestCase):
    def test_splice_continues_time_axis(self):
        import pandas as pd
        from ml.feature_selection import splice

        def mk(start, n, pir):
            return pd.DataFrame({"ts": [start + i for i in range(n)], "t": 28.0, "h": 50.0, "ldr_raw": 0,
                                 "pir": pir, "ir_raw": 0})

        a, b = mk(100.0, 200, 1), mk(5000.0, 300, 0)
        samples, t_sp = splice(a, b, tail_s=120, head_s=180)
        ts = [s["ts"] for s in samples]
        self.assertEqual(t_sp, 300.0)
        self.assertTrue(all(y - x == 1.0 for x, y in zip(ts, ts[1:])))
        self.assertEqual(len(samples), 121 + 181)

    def test_latency(self):
        from ml.feature_selection import latency

        tr = [{"ts": 10.0, "stable": "NYAMAN", "last_motion": 9.0},
              {"ts": 13.0, "stable": "NYAMAN", "last_motion": 12.0},
              {"ts": 31.0, "stable": "BOROS", "last_motion": 15.0},
              {"ts": 34.0, "stable": "BOROS", "last_motion": 15.0}]
        r = latency(tr, 12.5, "NYAMAN", "BOROS")
        self.assertTrue(r["pre_splice_ok"])
        self.assertEqual(r["latency_s"], 18.5)
        self.assertEqual(r["latency_from_last_motion_s"], 16.0)
        self.assertTrue(r["within_target"])
        self.assertIsNone(latency(tr, 12.5, "NYAMAN", "KOSONG")["latency_s"])

    def test_configs(self):
        from app.features import FEATURE_NAMES
        from ml.feature_selection import CONFIGS

        self.assertEqual(CONFIGS["B"]["cap"], 30.0)
        self.assertNotIn("secs_since_motion", CONFIGS["C"]["features"])
        self.assertEqual(len(CONFIGS["C"]["features"]), len(FEATURE_NAMES) - 1)


if __name__ == "__main__":
    unittest.main()
