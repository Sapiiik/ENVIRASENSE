"""Unit test app/predictor.py (tanpa sklearn untuk sebagian besar test)."""
import importlib.util
import json
import math
import tempfile
import unittest
from pathlib import Path

from app.features import FEATURE_NAMES
from app.predictor import Prediction, Predictor, Smoother

HAS_SKLEARN = all(importlib.util.find_spec(m) for m in ("sklearn", "joblib"))


def P(label, conf):
    return Prediction(label, conf, {label: conf})


class TestSmoother(unittest.TestCase):
    def test_none_before_stable(self):
        s = Smoother()
        self.assertIsNone(s.update(P("GERAH", 0.9)))

    def test_two_consecutive(self):
        s = Smoother(n=2, min_conf=0.60)
        s.update(P("GERAH", 0.9))
        self.assertEqual(s.update(P("GERAH", 0.8)), "GERAH")
        # heartbeat: label stabil dikirim ulang
        self.assertEqual(s.update(P("GERAH", 0.8)), "GERAH")

    def test_low_confidence_keeps_previous(self):
        s = Smoother()
        s.update(P("NYAMAN", 0.9)); s.update(P("NYAMAN", 0.9))
        s.update(P("GERAH", 0.55))
        self.assertEqual(s.update(P("GERAH", 0.95)), "NYAMAN")
        self.assertEqual(s.update(P("GERAH", 0.95)), "GERAH")

    def test_flip_flop_keeps_previous(self):
        s = Smoother()
        s.update(P("KOSONG", 0.9)); s.update(P("KOSONG", 0.9))
        for lab in ["BOROS", "KOSONG", "BOROS"]:
            out = s.update(P(lab, 0.9))
        self.assertEqual(out, "KOSONG")

    def test_none_prediction_breaks_streak(self):
        s = Smoother()
        s.update(P("BOROS", 0.9))
        self.assertIsNone(s.update(None))
        self.assertIsNone(s.update(P("BOROS", 0.9)))
        self.assertEqual(s.update(P("BOROS", 0.9)), "BOROS")


class FakeModel:
    classes_ = ["GERAH", "KOSONG"]

    def predict_proba(self, x):
        import numpy as np

        return np.array([[0.2, 0.8]] * len(x))


class TestPredictor(unittest.TestCase):
    def test_load_none_when_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(Predictor.load(d))
        self.assertIsNone(Predictor.load("tidak/ada/folder"))

    def test_predict_with_fake_model(self):
        meta = {"features": list(FEATURE_NAMES)}
        p = Predictor(FakeModel(), meta)
        feat = {k: 1.0 for k in FEATURE_NAMES}
        out = p.predict(feat)
        self.assertEqual(out.label, "KOSONG")
        self.assertAlmostEqual(out.confidence, 0.8)
        self.assertEqual(set(out.proba), {"GERAH", "KOSONG"})

    def test_nan_without_impute_returns_none(self):
        p = Predictor(FakeModel(), {"features": list(FEATURE_NAMES)})
        feat = {k: 1.0 for k in FEATURE_NAMES}
        feat["t_mean"] = math.nan
        self.assertIsNone(p.predict(feat))
        p2 = Predictor(FakeModel(), {"features": list(FEATURE_NAMES), "impute": {"t_mean": 27.0}})
        self.assertIsNotNone(p2.predict(feat))

    @unittest.skipUnless(HAS_SKLEARN, "scikit-learn/joblib belum terpasang")
    def test_load_real_model(self):
        import joblib
        import numpy as np
        from sklearn.tree import DecisionTreeClassifier

        x = np.array([[0.0] * len(FEATURE_NAMES), [1.0] * len(FEATURE_NAMES)] * 5)
        y = ["KOSONG", "GERAH"] * 5
        m = DecisionTreeClassifier().fit(x, y)
        with tempfile.TemporaryDirectory() as d:
            joblib.dump(m, Path(d) / "model.joblib")
            (Path(d) / "meta.json").write_text(json.dumps({"features": list(FEATURE_NAMES)}))
            p = Predictor.load(d)
            self.assertIsNotNone(p)
            self.assertEqual(p.predict({k: 1.0 for k in FEATURE_NAMES}).label, "GERAH")


if __name__ == "__main__":
    unittest.main()
