import math
import unittest

from app.serial_proto import (
    Ack, Data, Hello, Status, fmt_label, fmt_mode, fmt_ping, fmt_rec, parse_line,
)


class TestParse(unittest.TestCase):
    def test_data_ok(self):
        m = parse_line("D,1024,1024337,28.0,71.0,4095,0,1\r\n")
        self.assertIsInstance(m, Data)
        self.assertEqual((m.seq, m.ms, m.t, m.h, m.ldr_raw, m.pir, m.ir_raw),
                         (1024, 1024337, 28.0, 71.0, 4095, 0, 1))

    def test_data_nan(self):
        m = parse_line("D,5,5000,nan,nan,0,1,0")
        self.assertIsInstance(m, Data)
        self.assertTrue(math.isnan(m.t) and math.isnan(m.h))

    def test_data_inf_becomes_nan(self):
        m = parse_line("D,5,5000,inf,50,0,1,0")
        self.assertTrue(math.isnan(m.t))

    def test_data_bytes(self):
        self.assertIsInstance(parse_line(b"D,1,1000,25.0,60.0,0,0,1\n"), Data)

    def test_to_sample(self):
        s = parse_line("D,7,7000,25.5,60.0,0,1,1").to_sample(123.0)
        self.assertEqual(s, {"ts": 123.0, "seq": 7, "t": 25.5, "h": 60.0,
                             "ldr_raw": 0, "pir": 1, "ir_raw": 1})

    def test_hello_ack_status(self):
        self.assertEqual(parse_line("H,ENVIRA,1,0.3.0"), Hello(1, "0.3.0"))
        self.assertEqual(parse_line("A,57,GERAH,AI"), Ack(57, "GERAH", "AI"))
        self.assertEqual(parse_line("A,1,-,LOG"), Ack(1, "-", "LOG"))
        self.assertEqual(parse_line("S,WDT,NO_AI"), Status("WDT", "NO_AI"))
        self.assertEqual(parse_line("S,ERR,a,b"), Status("ERR", "a,b"))

    def test_bad_input_returns_none(self):
        bad = [
            "", "\n", "   ", "D", "D,", "D,1,2,3", "D,1,2,28.0,71.0,4095,0",
            "D,1,2,28.0,71.0,4095,0,1,9", "D,x,2,28.0,71.0,4095,0,1",
            "D,1,2,abc,71.0,4095,0,1", "D,1,2,28.0,71.0,40.5,0,1",
            "H,OTHER,1,0.3.0", "H,ENVIRA,x,0.3", "A,1,GERAH,FOO", "A,x,GERAH,AI",
            "S,", "Z,1,2", "ets Jun  8 2016 00:22:57", "\x00\xff garbage",
            b"\xff\xfe\x00", None, 123, ["D"],
        ]
        for b in bad:
            with self.subTest(b=b):
                self.assertIsNone(parse_line(b))


class TestFormat(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(fmt_label(57, "GERAH", 87), "L,57,GERAH,87\n")
        self.assertEqual(fmt_label(1, "KOSONG", 86.6), "L,1,KOSONG,87\n")
        self.assertEqual(fmt_label(1, "KOSONG", 150), "L,1,KOSONG,100\n")
        self.assertEqual(fmt_label(1, "KOSONG", float("nan")), "L,1,KOSONG,0\n")
        self.assertEqual(fmt_mode(1, "LOG"), "M,1,LOG\n")
        self.assertEqual(fmt_mode(2, "AI"), "M,2,AI\n")
        self.assertEqual(fmt_rec(2, "BOROS"), "R,2,BOROS\n")
        self.assertEqual(fmt_ping(3), "P,3\n")

    def test_invalid_label_or_mode_raises(self):
        with self.assertRaises(ValueError):
            fmt_label(1, "PANAS", 50)
        with self.assertRaises(ValueError):
            fmt_mode(1, "AUTO")
        with self.assertRaises(ValueError):
            fmt_rec(1, "")


if __name__ == "__main__":
    unittest.main()
