import os
import shutil
import tempfile
import unittest
from dataclasses import dataclass, field
from datetime import datetime

from app.bridge import BridgeCore, env_get, load_env_file
from app.collect import CSV_COLUMNS, make_row, make_session_id, setup_lines
from app.serial_proto import parse_line


# ---------- fake ----------
class FakeStore:
    def __init__(self):
        self.readings, self.predictions, self.events = [], [], []

    def insert_reading(self, sample, source="live"):
        self.readings.append((sample, source))

    def insert_prediction(self, ts, label, confidence, proba=None, sent_label=None, features=None):
        self.predictions.append((ts, label, confidence, proba, sent_label, features))

    def insert_event(self, kind, detail="", ts=None):
        self.events.append((kind, detail))

    def kinds(self):
        return [k for k, _ in self.events]


class FakeFeaturizer:
    """Emit fitur tiap 3 sampel (meniru hop)."""

    def __init__(self):
        self.n = 0

    def push(self, sample):
        self.n += 1
        return {"x": sample["seq"]} if self.n % 3 == 0 else None

    def reset(self):
        self.n = 0


@dataclass
class Pred:
    label: str
    confidence: float
    proba: dict = field(default_factory=dict)


class ScriptedPredictor:
    def __init__(self, preds):
        self.preds = list(preds)

    def predict(self, feat):
        return self.preds.pop(0) if self.preds else None


class SimpleSmoother:
    """Sama perilakunya dengan SPEC §5.4: 2x sama & conf>=0.6, kembalikan label stabil."""

    def __init__(self):
        self.prev, self.stable = None, None

    def update(self, p):
        if p is None:
            self.prev = None
            return self.stable
        if self.prev and self.prev.label == p.label and min(self.prev.confidence, p.confidence) >= 0.6:
            self.stable = p.label
        self.prev = p
        return self.stable

    def reset(self):
        self.prev, self.stable = None, None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        self.t += 1.0
        return self.t


def d_line(seq, t="28.0", h="70.0"):
    return f"D,{seq},{seq * 1000},{t},{h},4095,0,1\n"


def feed(core, start, n):
    out = []
    for s in range(start, start + n):
        out += core.handle_line(d_line(s))
    return out


class TestBridgeCore(unittest.TestCase):
    def make(self, preds, predictor=True):
        self.store = FakeStore()
        pr = ScriptedPredictor(preds) if predictor else None
        return BridgeCore(self.store, FakeFeaturizer(), pr, SimpleSmoother(), clock=Clock())

    def test_start_and_stop_lines(self):
        core = self.make([])
        self.assertEqual(core.start_lines(), ["P,1\n", "M,2,AI\n"])
        self.assertEqual(core.stop_lines(), ["M,3,LOG\n"])

    def test_no_model_no_crash_no_label(self):
        core = self.make([], predictor=False)
        self.assertIn("NO_MODEL", self.store.kinds())
        out = feed(core, 1, 12)
        self.assertEqual(out, [])
        self.assertEqual(len(self.store.readings), 12)
        self.assertEqual(self.store.predictions, [])

    def test_smoothing_and_heartbeat(self):
        core = self.make([
            Pred("GERAH", 0.9, {"GERAH": 0.9}),
            Pred("GERAH", 0.8, {"GERAH": 0.8}),      # stabil -> kirim
            Pred("NYAMAN", 0.7, {"NYAMAN": 0.7, "GERAH": 0.3}),  # belum stabil -> heartbeat GERAH
            Pred("NYAMAN", 0.5, {"NYAMAN": 0.5, "GERAH": 0.4}),  # conf rendah -> tetap GERAH
            Pred("NYAMAN", 0.9, {"NYAMAN": 0.9}),
            Pred("NYAMAN", 0.9, {"NYAMAN": 0.9}),    # stabil -> NYAMAN
        ])
        sent = feed(core, 1, 18)   # 6 hop
        labels = [parse_line_l(x) for x in sent]
        self.assertEqual([l for l, _ in labels], ["GERAH"] * 4 + ["NYAMAN"])
        self.assertEqual(labels[0][1], 80)          # conf dari prediksi terakhir
        self.assertEqual(labels[1][1], 30)          # proba GERAH di prediksi NYAMAN
        self.assertEqual(len(self.store.predictions), 6)
        self.assertEqual(self.store.predictions[-1][4], "NYAMAN")   # sent_label
        self.assertIn("LABEL", self.store.kinds())

    def test_seq_strictly_increasing(self):
        core = self.make([Pred("KOSONG", 0.9, {"KOSONG": 0.9})] * 5)
        sent = feed(core, 1, 15)
        seqs = [int(x.split(",")[1]) for x in sent]
        self.assertEqual(seqs, sorted(set(seqs)))

    def test_bad_lines_ignored_and_rate_limited(self):
        core = self.make([])
        for ln in ["garbage", "", "D,1,2", "\xff\xfe", b"\x00\x01", "ets Jun 8 2016"]:
            self.assertEqual(core.handle_line(ln), [])
        self.assertEqual(self.store.readings, [])
        self.assertEqual(self.store.kinds().count("BAD_LINE"), 1)

    def test_hello_triggers_mode_ai_and_status_logged(self):
        core = self.make([])
        out = core.handle_line("H,ENVIRA,1,0.3.0\n")
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("M,") and out[0].endswith(",AI\n"))
        self.assertEqual(core.handle_line("S,WDT,NO_AI\n"), [])
        self.assertIn("ESP_WDT", self.store.kinds())
        self.assertEqual(core.handle_line("A,5,GERAH,AI\n"), [])

    def test_nan_sample_stored(self):
        core = self.make([])
        core.handle_line("D,1,1000,nan,nan,0,0,1\n")
        s = self.store.readings[0][0]
        self.assertNotEqual(s["t"], s["t"])  # nan

    def test_esp_reset_resets_stream(self):
        core = self.make([Pred("GERAH", 0.9, {"GERAH": 0.9})] * 10)
        feed(core, 100, 6)
        self.assertEqual(core.last_sent, "GERAH")
        core.handle_line(d_line(1))
        self.assertIn("ESP_RESET", self.store.kinds())
        self.assertIsNone(core.last_sent)

    def test_predictor_exception_does_not_crash(self):
        class Boom:
            def predict(self, feat):
                raise RuntimeError("x")
        store = FakeStore()
        core = BridgeCore(store, FakeFeaturizer(), Boom(), SimpleSmoother(), clock=Clock())
        self.assertEqual(feed(core, 1, 6), [])
        self.assertIn("PREDICT_ERR", store.kinds())

    def test_out_of_spec_label_not_sent(self):
        core = self.make([Pred("PANAS", 0.9, {"PANAS": 0.9})] * 3)
        self.assertEqual(feed(core, 1, 9), [])
        self.assertIn("BAD_LABEL", self.store.kinds())


def parse_line_l(line):
    parts = line.strip().split(",")
    assert parts[0] == "L", line
    return parts[2], int(parts[3])


class TestRealModules(unittest.TestCase):
    """Integrasi dengan features.py & Smoother asli bila tersedia (model tetap fake)."""

    def test_with_real_featurizer_and_smoother(self):
        try:
            from app.features import WindowFeaturizer
            from app.predictor import Smoother
        except ImportError as e:  # modul agent lain belum ada
            self.skipTest(f"modul belum tersedia: {e}")
        store = FakeStore()
        core = BridgeCore(store, WindowFeaturizer(), ScriptedPredictor([Pred("NYAMAN", 0.9, {"NYAMAN": 0.9})] * 50),
                          Smoother(n=2, min_conf=0.60), clock=Clock())
        sent = feed(core, 1, 40)
        self.assertTrue(sent)
        self.assertTrue(all(s.startswith("L,") and ",NYAMAN,90" in s for s in sent))
        self.assertGreater(len(store.predictions), 0)


class TestEnvAndCollect(unittest.TestCase):
    def test_load_env_file(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, ".env")
            with open(p, "w", encoding="utf-8") as f:
                f.write("# komentar\nSERIAL_PORT=COM7\nLIVE_DB = \"x/y.db\"\n"
                        "DASHBOARD_MODE=live           # live | simulation\nBROKEN\nEMPTY=\n")
            env = load_env_file(p)
            self.assertEqual(env["SERIAL_PORT"], "COM7")
            self.assertEqual(env["LIVE_DB"], "x/y.db")
            self.assertEqual(env["DASHBOARD_MODE"], "live")
            self.assertEqual(env_get("EMPTY", "dflt", env), "dflt")
            self.assertEqual(load_env_file(os.path.join(d, "nope")), {})
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_collect_helpers(self):
        sid = make_session_id(3, "GERAH", datetime(2026, 12, 3, 14, 5))
        self.assertEqual(sid, "S03_GERAH_20261203-1405")
        self.assertEqual(CSV_COLUMNS, ["ts_pc", "session_id", "label", "seq", "ms",
                                       "t", "h", "ldr_raw", "pir", "ir_raw"])
        row = make_row(1.5, sid, "GERAH", parse_line("D,1,1000,nan,70.0,4095,0,1"))
        self.assertEqual(row, ["1.500", sid, "GERAH", 1, 1000, "nan", "70.0", 4095, 0, 1])
        self.assertEqual(setup_lines(1, "BOROS"), ["P,1\n", "M,2,LOG\n", "R,3,BOROS\n"])


if __name__ == "__main__":
    unittest.main()
