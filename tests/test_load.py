"""보조금24에서 고른 정책 합치기와 신청 기간 고치기 시험 (인터넷·DB 없이). 실행: .venv/bin/python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import load  # noqa: E402

COLS = load.TABLES["youthcenter_policy"][2].split()
PICK = {"plcyNo": "20261111O00086000001", "plcyNm": "마포 장학금", "zipCdNm": "서울 마포구", "cashType": "현금", "aplyPrdSeCdNm": "마감",
        "aplyYmd_end": "2026-10-07", "schoolCdNm": "고교 재학|대학 재학", "sprtTrgtMaxAge": "29"}


class Picks(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.csv = self.dir / "gov24_policy.csv"

    def write(self, **change):
        pd.DataFrame([{**dict.fromkeys(COLS, ""), **PICK, **change}]).to_csv(self.csv, index=False, encoding="utf-8-sig")

    def dates(self, **change):
        path = self.dir / "policy_dates.csv"
        fix = {"plcyNo": "20260101005400200002", "aplyPrdSeCdNm": "특정기간", "aplyYmd_start": "2026-06-01", "aplyYmd_end": "2026-11-30",
               "checked": "2026-12-30", "quote": "신청기간 6월~11월", "url": "https://www.moel.go.kr/1"}
        pd.DataFrame([{**fix, **change}]).to_csv(path, index=False, encoding="utf-8-sig")
        return path

    def test_온통청년_뒤에_붙는다(self):
        self.write()
        ours = {**dict.fromkeys(COLS), "plcyNo": "20260101005400200001", "plcyNm": "월세", "zipCdNm": ["전국"], "상시": True}
        pd.DataFrame([ours]).to_parquet(self.dir / "youthcenter_policy.parquet")
        with patch.object(load.pp2, "PREP2", self.dir), patch.object(load.picks, "__defaults__", (self.csv,)), \
                patch.object(load.fix_dates, "__defaults__", (self.dates(),)):
            _, items, _, details = load.statements("youthcenter_policy")
        first, pick = (dict(zip(load.ITEM_COLS, i)) for i in items)
        self.assertEqual((first["title"], first["always_open"], first["region_sido"]), ("월세", True, ["전국"]))
        self.assertEqual((pick["item_id"], pick["region_sido"], pick["region_gu"], pick["age_min"], pick["age_max"], pick["apply_end"], pick["always_open"]),
                         ("policy:20261111O00086000001", ["서울"], ["마포구"], None, 29, "2026-10-07", False))
        self.assertIn(["고교 재학", "대학 재학"], details[1])

    def test_이상한_값이면_멈춘다(self):
        for bad in ({"plcyNo": "3.14E+11"}, {"zipCdNm": "마포구"}, {"cashType": ""}, {"aplyYmd_end": "2026.10.7"}, {"없는칸": "1"}):
            self.write(**bad)
            with self.subTest(bad), self.assertRaises(SystemExit):
                load.picks(self.csv)

    def test_확인한_신청_기간으로_바꾼다(self):
        row = {"plcyNo": "20260101005400200002", "lastMdfcnDt": "2026-12-30", "aplyPrdSeCdNm": "상시", "aplyYmd_start": None, "aplyYmd_end": None, "상시": True}
        other = {**row, "plcyNo": "20260101005400200003"}
        got = lambda path, **change: [(r["aplyPrdSeCdNm"], r["aplyYmd_end"], r["상시"]) for r in load.fix_dates(pd.DataFrame([{**row, **change}, other]), path)]  # noqa: E731
        kept = ("상시", None, True)
        self.assertEqual(got(self.dates()), [("특정기간", "2026-11-30", False), kept])
        self.assertEqual(got(self.dates(), lastMdfcnDt="2026-12-31"), [kept, kept])  # 확인한 뒤에 원본이 고쳐졌으면 그대로
        self.assertEqual(got(self.dates(aplyPrdSeCdNm="마감", aplyYmd_start="", aplyYmd_end="")), [("마감", None, False), kept])

    def test_이상한_신청_기간이면_멈춘다(self):
        for bad in ({"aplyYmd_end": "2026.11.30"}, {"aplyYmd_end": ""}, {"aplyYmd_start": "2026-12-01"}, {"aplyPrdSeCdNm": "상시"}, {"quote": ""}, {"url": "없음"}):
            with self.subTest(bad), self.assertRaises(SystemExit):
                load.fix_dates(pd.DataFrame([{"plcyNo": "1"}]), self.dates(**bad))


if __name__ == "__main__":
    unittest.main()
