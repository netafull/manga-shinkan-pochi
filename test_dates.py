"""発売日の検証（build.valid_dates / load_all）。不正な1件でビルド全体を止めない。"""
import datetime
import json
import tempfile
import unittest
from pathlib import Path

import build

REF = datetime.date(2026, 12, 5)


def rec(i, rd):
    return {"id": str(i), "isbn13": f"97840000{i:05d}", "isbn10": None, "title": f"本{i}", "volume": 1,
            "series_key": f"本{i}", "series_title": f"本{i}", "author": "", "publisher": "小学館", "label": "",
            "release_date": rd, "source_url": None, "editions": []}


class ValidDatesTest(unittest.TestCase):
    def run_valid(self, dates):
        return [b["release_date"] for b in build.valid_dates([rec(i, d) for i, d in enumerate(dates)], REF)]

    def test_valid_kept(self):
        self.assertEqual(self.run_valid(["2026-12-05", "2027-02-28", "2026-11-02"]),
                         ["2026-12-05", "2027-02-28", "2026-11-02"])

    def test_nonexistent_day_dropped(self):
        self.assertEqual(self.run_valid(["2027-02-31", "2026-12-10"]), ["2026-12-10"])

    def test_year_month_only_dropped(self):
        self.assertEqual(self.run_valid(["2026-12", "2026-12-10"]), ["2026-12-10"])

    def test_out_of_range_dropped(self):
        self.assertEqual(self.run_valid(["2024-01-01", "2030-01-01", "2026-12-10"]), ["2026-12-10"])

    def test_garbage_and_empty(self):
        self.assertEqual(self.run_valid(["", None, "abc", "2026/12/10", "2026-12-10"]), ["2026-12-10"])

    def test_warning_printed(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            build.valid_dates([rec(1, "2027-02-31")], REF)
        self.assertIn("警告", buf.getvalue())
        self.assertIn("2027-02-31", buf.getvalue())

    def test_load_all_survives_bad_date(self):
        import os
        old = os.environ.get("SHINKAN_TODAY")
        os.environ["SHINKAN_TODAY"] = REF.isoformat()
        try:
            with tempfile.TemporaryDirectory() as t:
                d = Path(t)
                (d / "books.json").write_text(json.dumps([rec(1, "2027-02-31"), rec(2, "2026-12"), rec(3, "2026-12-20")]),
                                              encoding="utf-8")
                books, _ = build.load_all(d)
            self.assertEqual([b["release_date"] for b in books], ["2026-12-20"])
        finally:
            if old is None:
                os.environ.pop("SHINKAN_TODAY", None)
            else:
                os.environ["SHINKAN_TODAY"] = old


if __name__ == "__main__":
    unittest.main()
