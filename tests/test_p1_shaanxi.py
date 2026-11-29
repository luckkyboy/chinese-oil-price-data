from __future__ import annotations

import unittest
from pathlib import Path

from oilprice.parsers import parse_notice


COMPLETE_TABLE_TEXT = """
自 2026 年 7 月 3 日 24 时起
汽油
价区 89号 92号 95号
中北部价区 7.41 7.90 8.47
陕南价区 7.51 8.00 8.57
柴油
价区 0号 -10号 -20号 -35号
西安市区 7.20 7.63 8.01 8.26
其他价区 7.30 7.73 8.11 8.36
"""


class ShaanxiParserTests(unittest.TestCase):
    def test_actual_november_ocr_with_missing_gasoline_heading(self) -> None:
        ocr = (Path(__file__).parent / "fixtures/shaanxi-2026-11-26.ocr.txt").read_text(encoding="utf-8")
        text = "现将我省汽、柴油最高零售价格公布如下，自2026年11月26日24时起执行。\n" + ocr
        result = parse_notice("shaanxi", text)
        self.assertEqual(result["adjustment_date"], "2026-11-26")
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual([zone["items"] for zone in result["extracted_zones"]], [
            {"89": 7.45, "92": 7.90, "95": 8.35, "0": 7.58},
            {"89": 7.53, "92": 7.98, "95": 8.43, "0": 7.75},
            {"89": 7.45, "92": 7.90, "95": 8.35, "0": 7.75},
        ])

    def test_expands_gasoline_and_diesel_rows_into_three_location_zones(self) -> None:
        result = parse_notice("shaanxi", COMPLETE_TABLE_TEXT)

        self.assertEqual(result["adjustment_date"], "2026-07-03")
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(
            result["extracted_zones"],
            [
                {
                    "zone_code": "shaanxi-1",
                    "zone_name": "中北部价区（西安市区）",
                    "items": {"89": 7.41, "92": 7.90, "95": 8.47, "0": 7.20},
                    "note": "汽油对应：中北部价区；柴油对应：西安市区",
                },
                {
                    "zone_code": "shaanxi-2",
                    "zone_name": "陕南价区",
                    "items": {"89": 7.51, "92": 8.00, "95": 8.57, "0": 7.30},
                    "note": "汽油对应：陕南价区；柴油对应：其他价区",
                },
                {
                    "zone_code": "shaanxi-3",
                    "zone_name": "中北部价区（西安市区外）",
                    "items": {"89": 7.41, "92": 7.90, "95": 8.47, "0": 7.30},
                    "note": "汽油对应：中北部价区；柴油对应：其他价区",
                },
            ],
        )
        self.assertEqual(
            result["extracted_prices"],
            {"89": 7.41, "92": 7.90, "95": 8.47, "0": 7.20},
        )

    def test_incomplete_table_uses_generic_fallback_and_keeps_adjustment_date(self) -> None:
        incomplete_text = """
        自2026年7月3日24时起
        汽油
        中北部价区 7.41 7.90 8.47
        柴油
        西安市区 7.20 7.63 8.01 8.26
        92号汽油调整为每升8.12元
        """

        result = parse_notice("shaanxi", incomplete_text)

        self.assertEqual(
            result,
            {
                "adjustment_date": "2026-07-03",
                "extracted_prices": {"92": 8.12},
                "extracted_zones": [
                    {
                        "zone_code": "default",
                        "zone_name": "默认价区",
                        "items": {"92": 8.12},
                    }
                ],
                "confidence": "medium",
            },
        )

    def test_normalizes_common_ocr_zone_label_errors(self) -> None:
        ocr_text = """
        自2026年8月28日24时起
        汽 油
        价区 89号 92号 95号
        中北培阶区 7.52 7.97 8.42
        陕南价 区 7.59 8.05 8.50
        柴 油
        价区 0号 -10号 -20号 -35号
        西安 市区 7.65 8.10 8.49 8.79
        其 他价区 7.82 8.28 8.68 8.99
        """

        result = parse_notice("shaanxi", ocr_text)

        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["extracted_prices"], {"89": 7.52, "92": 7.97, "95": 8.42, "0": 7.65})
        self.assertEqual(len(result["extracted_zones"]), 3)


if __name__ == "__main__":
    unittest.main()
