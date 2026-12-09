"""Tes AI Assistant (app/llm.py). Tanpa jaringan: provider di-mock."""
import json
import os
import unittest
from unittest import mock

from app import llm

FAKE_KEY = "FAKE-test-key-not-a-real-secret-0000"
T0 = 1_800_000_000.0


def sample_data():
    readings = []
    for i in range(30):
        readings.append({"ts": T0 + i, "seq": i, "t": 30.0 + (i % 3) * 0.5, "h": 70.0,
                         "ldr_raw": 0, "pir": 1 if i == 20 else 0, "ir_raw": 0})
    preds = [
        {"ts": T0 + 15, "label": "NYAMAN", "confidence": 0.55,
         "proba": {"NYAMAN": 0.55, "GERAH": 0.45}, "sent_label": None},
        {"ts": T0 + 18, "label": "GERAH", "confidence": 0.8,
         "proba": {"NYAMAN": 0.2, "GERAH": 0.8}, "sent_label": None},
        {"ts": T0 + 21, "label": "GERAH", "confidence": 0.87,
         "proba_json": json.dumps({"NYAMAN": 0.13, "GERAH": 0.87}), "sent_label": "GERAH"},
    ]
    return readings, preds


def ctx():
    r, p = sample_data()
    return llm.build_context(r, p, "simulation", model_status="model dimuat", now=T0 + 30)


class TestBuildContext(unittest.TestCase):
    def test_values_from_samples(self):
        c = ctx()
        self.assertEqual(c["mode"], "SIMULATION")
        lr = c["latest_reading"]
        self.assertEqual(lr["t_c"], 31.0)  # i=29 -> 29 % 3 = 2
        self.assertEqual(lr["h_pct"], 70.0)
        self.assertEqual(lr["age_s"], 1.0)
        self.assertEqual(lr["light"], "terang")  # ldr_raw 0 = terang
        self.assertFalse(lr["pir_motion"])
        lp = c["latest_prediction"]
        self.assertEqual(lp["label"], "GERAH")
        self.assertEqual(lp["confidence_pct"], 87.0)
        self.assertEqual(lp["proba_pct"], {"NYAMAN": 13.0, "GERAH": 87.0})
        self.assertEqual(lp["sent_label"], "GERAH")
        act = c["actuator_by_label"]
        self.assertEqual(act["basis_label"], "GERAH")
        self.assertEqual(act["kipas_ch2"], "ON")
        s = c["summary"]
        self.assertEqual(s["n_readings"], 30)
        self.assertEqual(s["per_label"]["GERAH"]["count"], 2)
        self.assertEqual(s["per_label"]["NYAMAN"]["count"], 1)
        self.assertEqual(s["per_label"]["NYAMAN"]["duration_s"], 3.0)
        self.assertEqual(s["t_c"], {"min": 30.0, "max": 31.0, "mean": 30.5})
        self.assertEqual(s["secs_since_last_motion"], 10.0)
        self.assertIsNotNone(s["heat_index_c"])
        json.dumps(c)  # harus JSON-able

    def test_empty_is_null(self):
        c = llm.build_context([], [], "LIVE")
        self.assertIsNone(c["latest_reading"])
        self.assertIsNone(c["latest_prediction"])
        self.assertIsNone(c["summary"])
        self.assertFalse(llm.has_data(c))

    def test_nan_sensor_is_null(self):
        c = llm.build_context([{"ts": T0, "t": float("nan"), "h": None, "ldr_raw": None,
                                "pir": None, "ir_raw": None}], [], "LIVE", now=T0)
        lr = c["latest_reading"]
        self.assertIsNone(lr["t_c"])
        self.assertIsNone(lr["heat_index_c"])
        self.assertIsNone(lr["light"])
        self.assertIsNone(c["summary"]["t_c"])
        json.dumps(c)

    def test_unsent_label_has_no_actuator_mapping(self):
        r, p = sample_data()
        c = llm.build_context(r, p[:2], "LIVE", now=T0 + 30)
        self.assertIsNone(c["actuator_by_label"]["basis_label"])


class TestAsk(unittest.TestCase):
    def test_empty_context_no_provider_call(self):
        empty = llm.build_context([], [], "LIVE")
        with mock.patch.object(llm, "_call_gemini") as g, mock.patch.object(llm, "_call_ollama") as o:
            res = llm.ask("Bagaimana ruangan?", empty, provider="gemini", api_key=FAKE_KEY)
        g.assert_not_called()
        o.assert_not_called()
        self.assertIn("data tidak tersedia", res.text.lower())

    def test_provider_none_offline_template(self):
        c = ctx()
        res = llm.ask("Kenapa GERAH?", c, provider="none")
        self.assertTrue(res.offline)
        self.assertEqual(res.provider_used, "offline")
        self.assertIn("mode offline", res.text)
        self.assertIn("GERAH", res.text)
        self.assertIn("87", res.text)
        self.assertIn("bukan pengganti sistem keselamatan", res.text)
        # template hanya memakai angka dari konteks
        self.assertEqual(llm.check_numbers(res.text, c), [])

    def test_gemini_no_key_offline(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            res = llm.ask("hai", ctx(), provider="gemini")
        self.assertTrue(res.offline)
        self.assertIn("GEMINI_API_KEY", res.warnings[0])

    def test_gemini_exception_fallback(self):
        client = mock.MagicMock()
        client.models.generate_content.side_effect = ConnectionError(f"no internet key={FAKE_KEY}")
        factory = mock.MagicMock(return_value=client)
        res = llm.ask("Kenapa GERAH?", ctx(), provider="gemini", api_key=FAKE_KEY,
                      model="m", gemini_client_factory=factory)
        factory.assert_called_once()
        self.assertTrue(res.offline)
        self.assertFalse(res.ok)
        self.assertIn("mode offline", res.text)
        blob = res.text + json.dumps(res.warnings)
        self.assertNotIn(FAKE_KEY, blob)

    def test_gemini_success_with_guard(self):
        client = mock.MagicMock()
        client.models.generate_content.return_value = mock.MagicMock(
            text="Label GERAH dengan confidence 87%, suhu 31 °C, kelembapan 99 %.")
        res = llm.ask("Kenapa GERAH?", ctx(), provider="gemini", api_key=FAKE_KEY, model="m",
                      gemini_client_factory=mock.MagicMock(return_value=client))
        self.assertTrue(res.ok)
        self.assertEqual(res.provider_used, "gemini")
        self.assertTrue(any("99" in w for w in res.warnings))
        self.assertIn("bukan pengganti sistem keselamatan", res.text)  # disclaimer ditambahkan
        # key tidak pernah dikirim di prompt/konteks
        kwargs = client.models.generate_content.call_args.kwargs
        self.assertNotIn(FAKE_KEY, str(kwargs))

    def test_key_echo_is_redacted(self):
        client = mock.MagicMock()
        client.models.generate_content.return_value = mock.MagicMock(text=f"key {FAKE_KEY}")
        res = llm.ask("key?", ctx(), provider="gemini", api_key=FAKE_KEY, model="m",
                      gemini_client_factory=mock.MagicMock(return_value=client))
        self.assertNotIn(FAKE_KEY, res.text)

    def test_key_not_in_context(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": FAKE_KEY}):
            c = ctx()
            res = llm.ask("x", c, provider="none")
        self.assertNotIn(FAKE_KEY, json.dumps(c))
        self.assertNotIn(FAKE_KEY, res.text)

    def test_ollama_exception_fallback(self):
        with mock.patch.object(llm, "_call_ollama", side_effect=TimeoutError("timeout")):
            res = llm.ask("x", ctx(), provider="ollama", model="llama3")
        self.assertTrue(res.offline)
        self.assertIn("TimeoutError", res.warnings[0])

    def test_unknown_provider_is_none(self):
        self.assertEqual(llm.resolve_provider("openai"), "none")
        self.assertEqual(llm.resolve_provider("gemini   # komentar"), "gemini")


class TestGuard(unittest.TestCase):
    def test_flags_invented_number(self):
        bad = llm.check_numbers("Suhu sekarang 42.7 °C dan confidence 87%.", ctx())
        self.assertEqual(bad, ["42.7"])

    def test_accepts_context_numbers_with_rounding(self):
        c = ctx()
        text = ("1. Suhu 30 °C (rata-rata 30,5), kelembapan 70%.\n"
                "2. Confidence 0.87 atau 87%, gerak terakhir 10 s lalu, pukul "
                f"{c['latest_reading']['time']}.")
        self.assertEqual(llm.check_numbers(text, c), [])

    def test_label_guard(self):
        warns = llm.guard_answer("Ruangan BOROS.", ctx())
        self.assertTrue(any("BOROS" in w for w in warns))


if __name__ == "__main__":
    unittest.main()
