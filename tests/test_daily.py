"""매일 데이터 업데이트(analysis/daily.py) 시험 (인터넷·DB 없이). 실행: .venv/bin/python -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))
import collect  # noqa: E402
import daily  # noqa: E402
import load  # noqa: E402

TODAY = date(2027, 1, 15)


def make_item(iid, source="policy", apply_end=None, content_hash="h1"):
    row = {c: None for c in load.ITEM_COLS}
    row.update(item_id=iid, source=source, title="제목", apply_end=apply_end, content_hash=content_hash)
    return tuple(row[c] for c in load.ITEM_COLS)


def make_stmts(src, items):
    return ("INSERT INTO item ...", items, f"INSERT INTO {load.TABLES[src][0]} ...", [(i[0],) for i in items])


class FakeCursor:
    def __init__(self, existing_by_source, lock_ok=True, active_counts=None):
        self.existing = existing_by_source
        self.lock_ok = lock_ok
        self.active_counts = active_counts or {}
        self.sqls = []
        self.many = []
        self._result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sqls.append((sql, params))
        if "pg_try_advisory_xact_lock" in sql:
            self._result = [(self.lock_ok,)]
        elif "FROM item WHERE source = %s AND is_active AND item_id = ANY(%s)" in sql:
            src, ids = params
            self._result = [(self.active_counts.get(src, len(set(ids))),)]
        elif "SELECT item_id, apply_end, content_hash, is_active FROM item" in sql:
            self._result = list(self.existing.get(params[0], []))
        else:
            self._result = []
        return self

    def executemany(self, sql, rows):
        self.many.append((sql, list(rows)))

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return list(self._result)


class FakeDB:
    def __init__(self, cur):
        self.cur = cur
        self.committed = False
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.committed = True
        else:
            self.rolled_back = True
        return False

    def cursor(self):
        return self.cur


class DailyCompareAndSkip(unittest.TestCase):
    def test_비교_새로_다시열림_바뀜_꺼짐_비활성재등장(self):
        existing = [
            ("policy:keep", date(2027, 2, 1), "h1", True),
            ("policy:changed", date(2027, 2, 1), "h_old", True),
            ("policy:reopen", date(2027, 1, 14), "h_old", True),
            ("policy:inactive_back", date(2027, 2, 1), "h_same", False),
            ("policy:off_active", date(2027, 2, 1), "h1", True),
            ("policy:off_inactive", date(2027, 2, 1), "h1", False),
        ]
        incoming = [
            make_item("policy:keep", "policy", "2027-02-01", "h1"),
            make_item("policy:changed", "policy", "2027-02-01", "h_new"),
            make_item("policy:reopen", "policy", "2027-01-15", "h_reopen"),
            make_item("policy:inactive_back", "policy", "2027-02-01", "h_same"),
            make_item("policy:new1", "policy", "2027-02-10", "h_n"),
        ]
        diff = daily.compare_source("policy", existing, incoming, TODAY)
        self.assertEqual(diff["new"], ["policy:new1"])
        self.assertEqual(diff["reopened"], ["policy:reopen"])
        self.assertEqual(diff["changed"], 2)   # changed + reopen
        self.assertEqual(diff["missing"], 1)   # off_active만 (off_inactive 제외)
        self.assertEqual(diff["off"], 0)       # 정책은 안 끄므로 off=0
        self.assertEqual(diff["total"], 5)
        self.assertEqual(diff["active"], 3)    # reopen(어제 마감) 제외, keep·changed·off_active 3건
        self.assertEqual(json.loads(daily.run_message("policy", diff))["off"], 0)

    def test_급감_기준은_마감전과_날짜없는_활성_수만_센다(self):
        existing = [
            ("housing_rent:expired", date(2027, 1, 14), "h1", True),   # 어제 마감 -> 제외
            ("housing_rent:today", date(2027, 1, 15), "h1", True),     # 오늘 마감 -> 포함
            ("housing_rent:future", date(2027, 2, 1), "h1", True),     # 미래 마감 -> 포함
            ("housing_rent:none1", None, "h1", True),                  # 날짜 없음 -> 포함
            ("housing_rent:none2", None, "h1", True),                  # 날짜 없음 -> 포함
            ("housing_rent:inactive", date(2027, 2, 1), "h1", False),  # 비활성 -> 제외
        ]
        # 유효 활성 4건, 이번 2건 -> 정확히 절반이라 통과
        incoming = [
            make_item("housing_rent:today", "housing_rent", "2027-01-15", "h1"),
            make_item("housing_rent:future", "housing_rent", "2027-02-01", "h1"),
        ]
        diff = daily.compare_source("housing_rent", existing, incoming, TODAY)
        self.assertEqual(diff["active"], 4)
        self.assertEqual(diff["off"], 3)   # expired + none1 + none2
        self.assertIsNone(daily.skip_reason("myhome_rent", diff, set()))
        # 이번 1건이면 4의 절반 미만이라 건너뜀
        diff_drop = daily.compare_source("housing_rent", existing, incoming[:1], TODAY)
        self.assertIsNotNone(daily.skip_reason("myhome_rent", diff_drop, set()))

    def test_다시열림은_정책과_주거만_세고_메시지_모양이_다르다(self):
        existing = [("recruit:1", date(2027, 1, 10), "h1", True)]
        incoming = [
            make_item("recruit:1", "recruit", "2027-01-20", "h2"),
            make_item("recruit:2", "recruit", "2027-01-25", "h3"),
        ]
        diff = daily.compare_source("recruit", existing, incoming, TODAY)
        self.assertEqual(diff["reopened"], [])
        self.assertEqual(json.loads(daily.run_message("recruit", diff)),
                         {"new": 1, "reopened": 0, "changed": 1, "off": 0})
        h_diff = daily.compare_source(
            "housing_rent",
            [("housing_rent:1", date(2027, 1, 14), "h1", True)],
            [make_item("housing_rent:1", "housing_rent", "2027-01-15", "h2"),
             make_item("housing_rent:2", "housing_rent", "2027-01-20", "h3")],
            TODAY,
        )
        self.assertEqual(json.loads(daily.run_message("housing_rent", h_diff)),
                         {"new": ["housing_rent:2"], "reopened": ["housing_rent:1"], "changed": 1, "off": 0})

    def test_건너뛰기_절반_경계와_수집실패(self):
        self.assertIsNotNone(daily.skip_reason("youthcenter_policy", {"total": 4, "active": 10}, set()))
        self.assertIsNone(daily.skip_reason("youthcenter_policy", {"total": 5, "active": 10}, set()))
        self.assertIsNotNone(daily.skip_reason("youthcenter_policy", {"total": 5, "active": 11}, set()))
        self.assertIsNone(daily.skip_reason("youthcenter_policy", {"total": 6, "active": 11}, set()))
        self.assertIsNone(daily.skip_reason("youthcenter_policy", {"total": 0, "active": 0}, set()))
        self.assertIn("수집 실패", daily.skip_reason("seoul_culture", {"total": 10, "active": 10}, {"seoul_culture"}))


class DailyExecution(unittest.TestCase):
    def _prepared(self, counts=None):
        counts = counts or {}
        out = {}
        for src in load.TABLES:
            source = load.ITEM[src][0]
            n = counts.get(src, 2)
            items = [make_item(f"{source}:{i}", source, "2027-02-01", f"h{i}") for i in range(n)]
            out[src] = make_stmts(src, items)
        return out

    def _existing(self, counts=None):
        counts = counts or {}
        out = {}
        for src in load.TABLES:
            source = load.ITEM[src][0]
            n = counts.get(src, 2)
            out[source] = [(f"{source}:{i}", date(2027, 2, 1), f"h{i}", True) for i in range(n)]
        return out

    def test_보기만_할_때_DB에_쓰는_문장을_안_부른다(self):
        cur = FakeCursor(self._existing())
        db = FakeDB(cur)
        prep = self._prepared()
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), \
             patch.object(daily.pipeline, "run", return_value=[]) as run_pipe, \
             patch.object(daily.load, "statements", side_effect=lambda s: prep[s]), \
             patch.object(daily.psycopg, "connect", return_value=db), \
             patch.object(daily, "run_after") as after, \
             contextlib.redirect_stdout(io.StringIO()) as out:
            code = daily.main(["--no-collect"])
        self.assertEqual(code, 0)
        self.assertIn("API에서 내려감(그대로 둠)", out.getvalue())
        self.assertIn("꺼짐", out.getvalue())
        run_pipe.assert_called_once_with(do_collect=False)
        after.assert_not_called()
        self.assertEqual(cur.many, [])
        for sql, _ in cur.sqls:
            self.assertTrue(sql.lstrip().upper().startswith("SELECT"), sql)
            self.assertNotIn("advisory", sql)

    def test_적재시_실패와_급감출처는_건너뛰고_ingest_run_적고_종료코드_1(self):
        cur = FakeCursor(self._existing({"public_recruit": 10}))
        db = FakeDB(cur)
        prep = self._prepared({"public_recruit": 4})   # 10건 중 4건 -> 건너뜀
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), \
             patch.object(daily.pipeline, "run", return_value=["seoul_culture"]), \
             patch.object(daily.load, "statements", side_effect=lambda s: prep[s]), \
             patch.object(daily.psycopg, "connect", return_value=db), \
             patch.object(daily, "run_after", return_value=True) as after, \
             contextlib.redirect_stdout(io.StringIO()):
            code = daily.main(["--apply"])
        self.assertEqual(code, 1)   # 건너뛴 출처가 있어 1
        self.assertTrue(db.committed)
        after.assert_called_once()
        # 잠금 획득 확인
        self.assertIn("pg_try_advisory_xact_lock", cur.sqls[0][0])
        # 건너뛴 culture, recruit과 정책(policy)은 UPDATE item 대상에서 제외
        updated_sources = [p[0] for s, p in cur.sqls if s.startswith("UPDATE item")]
        self.assertNotIn("culture", updated_sources)
        self.assertNotIn("recruit", updated_sources)
        self.assertNotIn("policy", updated_sources)
        self.assertEqual(set(updated_sources), {"training", "housing_rent", "housing_sale"})
        # ingest_run은 6개 출처 모두 기록 (seoul_culture -> 'culture')
        runs = {p[0]: p for s, p in cur.sqls if s.startswith("INSERT INTO ingest_run")}
        self.assertEqual(set(runs), {"policy", "recruit", "training", "culture", "housing_rent", "housing_sale"})
        self.assertEqual(runs["culture"][4], "SKIPPED")
        self.assertEqual(runs["recruit"][4], "SKIPPED")
        self.assertEqual(runs["policy"][4], "SUCCESS")
        self.assertEqual(json.loads(runs["policy"][5])["off"], 0)
        self.assertIsInstance(json.loads(runs["policy"][5])["new"], list)
        self.assertIsInstance(json.loads(runs["training"][5])["new"], int)

    def test_잠금_실패면_적재와_후속작업을_안_한다(self):
        cur = FakeCursor(self._existing(), lock_ok=False)
        db = FakeDB(cur)
        prep = self._prepared()
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), \
             patch.object(daily.pipeline, "run", return_value=[]), \
             patch.object(daily.load, "statements", side_effect=lambda s: prep[s]), \
             patch.object(daily.psycopg, "connect", return_value=db), \
             patch.object(daily, "run_after") as after, \
             contextlib.redirect_stdout(io.StringIO()):
            code = daily.main(["--apply", "--no-collect"])
        self.assertEqual(code, 1)
        self.assertEqual(cur.many, [])
        after.assert_not_called()

    def test_건수_불일치면_트랜잭션_되돌림_후속안돌림(self):
        cur = FakeCursor(self._existing(), active_counts={"policy": 999})
        db = FakeDB(cur)
        prep = self._prepared()
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@h/db"}), \
             patch.object(daily.pipeline, "run", return_value=[]), \
             patch.object(daily.load, "statements", side_effect=lambda s: prep[s]), \
             patch.object(daily.psycopg, "connect", return_value=db), \
             patch.object(daily, "run_after") as after, \
             contextlib.redirect_stdout(io.StringIO()) as out:
            code = daily.main(["--apply", "--no-collect"])
        self.assertEqual(code, 1)
        self.assertTrue(db.rolled_back)
        self.assertFalse(db.committed)
        after.assert_not_called()
        self.assertIn("되돌림", out.getvalue())

    def test_후속작업은_하나가_실패해도_다음이_돌고_주소를_노출하지_않는다(self):
        calls = []
        fake_pay_to = MagicMock()
        fake_pay_to.main.side_effect = lambda: (calls.append("pay_to"), (_ for _ in ()).throw(RuntimeError("postgresql://secret:pw@db/app")))
        fake_news = MagicMock()
        fake_news.main.side_effect = lambda argv: (calls.append(("news", argv)), 1)[1]
        fake_remind = MagicMock()
        fake_remind.main.side_effect = lambda argv: (calls.append(("remind", argv)), 0)[1]
        with patch.dict(sys.modules, {"pay_to": fake_pay_to, "app.mail.news": fake_news, "app.mail.remind": fake_remind}), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            ok = daily.run_after()
        self.assertFalse(ok)
        self.assertEqual(calls, ["pay_to", ("news", ["--send"]), ("remind", ["--send"])])
        self.assertIn("RuntimeError", out.getvalue())
        self.assertNotIn("secret", out.getvalue())
        self.assertNotIn("postgresql://", out.getvalue())

    def test_후속작업_불러오기_실패해도_다음_단계가_돈다(self):
        for broken in ("pay_to", "app.mail.news", "app.mail.remind"):
            with self.subTest(broken=broken):
                calls = []
                mods = {}
                for name in ("pay_to", "app.mail.news", "app.mail.remind"):
                    m = MagicMock()
                    if name == "pay_to":
                        m.main.side_effect = lambda n=name: (calls.append(n), None)[1]
                    else:
                        m.main.side_effect = lambda argv, n=name: (calls.append((n, argv)), 0)[1]
                    mods[name] = m

                def fake_import(name):
                    if name == broken:
                        raise ImportError(f"cannot import {name} from https://secret-key@example.com")
                    return mods[name]

                with patch.object(daily.importlib, "import_module", side_effect=fake_import), \
                     contextlib.redirect_stdout(io.StringIO()) as out:
                    ok = daily.run_after()
                self.assertFalse(ok)
                expected = [x for x in ("pay_to", ("app.mail.news", ["--send"]), ("app.mail.remind", ["--send"]))
                            if (x if isinstance(x, str) else x[0]) != broken]
                self.assertEqual(calls, expected)
                self.assertIn("ImportError", out.getvalue())
                self.assertNotIn("secret-key", out.getvalue())

    def test_수집_실패_출력에_응답_본문이_나오지_않는다(self):
        resp = MagicMock(status_code=500, text="SERVICE_KEY=MY_SECRET_KEY_123 ERROR")
        with patch.object(collect.requests, "get", return_value=resp), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            ok = collect.fetch("youthcenter_policy")
        self.assertFalse(ok)
        self.assertIn("500 실패", out.getvalue())
        self.assertNotIn("MY_SECRET_KEY_123", out.getvalue())


if __name__ == "__main__":
    unittest.main()
