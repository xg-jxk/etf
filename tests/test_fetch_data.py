import importlib.util
import os
import unittest

import pandas as pd


FETCH_DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts",
    "fetch_data.py",
)


def load_module():
    spec = importlib.util.spec_from_file_location("fetch_data_test_target", FETCH_DATA_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_data = load_module()


class FundMappingTests(unittest.TestCase):
    def test_core_codes_win_over_misleading_names(self):
        self.assertEqual(
            fetch_data.resolve_fund_target("510500", "某产品改名后的奇怪名称"),
            ("中证500", "code"),
        )
        self.assertEqual(
            fetch_data.resolve_fund_target("159919", "沪深300ETF嘉实"),
            ("沪深300", "code"),
        )

    def test_unmatched_funds_are_recorded(self):
        frame = pd.DataFrame([
            {"基金代码": "510500", "基金简称": "南方中证500ETF", "基金份额": 100.0},
            {"基金代码": "999999", "基金简称": "未知新产品", "基金份额": 50.0},
        ])
        funds, unmatched = fetch_data.extract_fund_records_from_frame("SSE", frame)
        self.assertIn("510500", funds)
        self.assertEqual(funds["510500"]["target"], "中证500")
        self.assertEqual(len(unmatched), 1)
        self.assertEqual(unmatched[0]["code"], "999999")


class AggregationTests(unittest.TestCase):
    def test_target_aggregate_cannot_be_smaller_than_single_product(self):
        fund_records = {
            "510500": {
                "code": "510500",
                "exchange": "SSE",
                "shares": 149.3537,
                "target": "中证500",
                "nav": 6.3512,
                "aum": 948.58,
            },
            "159922": {
                "code": "159922",
                "exchange": "SZSE",
                "shares": 83.6981,
                "target": "中证500",
                "nav": 6.3512,
                "aum": 531.58,
            },
        }
        targets = fetch_data.aggregate_targets_from_fund_records(fund_records)
        self.assertGreaterEqual(targets["中证500"]["shares"], fund_records["510500"]["shares"])
        self.assertAlmostEqual(targets["中证500"]["aum"], 948.58 + 531.58, places=2)
        self.assertAlmostEqual(targets["中证500"]["nav"], 6.3512, places=4)


class QualityTests(unittest.TestCase):
    def test_missing_core_product_marks_date_incomplete(self):
        fund_records = {
            code: {
                "shares": 10.0,
                "nav": 1.0,
                "aum": 10.0,
                "target": definition["target"],
            }
            for code, definition in fetch_data.CORE_ETFS.items()
            if code != "510500"
        }
        quality = fetch_data.build_fund_quality(
            "2026-11-27",
            {"SSE": True, "SZSE": True},
            fund_records,
            {},
            [],
        )
        self.assertEqual(quality["status"], "pending_review")
        self.assertIn("510500", quality["core_missing"])
        self.assertFalse(quality["core_complete"])

    def test_missing_nav_marks_date_incomplete(self):
        fund_records = {}
        for code, definition in fetch_data.CORE_ETFS.items():
            nav = None if code == "510500" else 1.0
            fund_records[code] = {
                "shares": 10.0,
                "nav": nav,
                "aum": 10.0 if nav is not None else None,
                "target": definition["target"],
            }
        quality = fetch_data.build_fund_quality(
            "2026-11-27",
            {"SSE": True, "SZSE": True},
            fund_records,
            {},
            [],
        )
        self.assertEqual(quality["status"], "pending_review")
        self.assertIn("510500", quality["core_nav_missing"])


if __name__ == "__main__":
    unittest.main()
