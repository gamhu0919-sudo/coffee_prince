import unittest
from datetime import date
from decimal import Decimal

from src.real_estate_compare import (
    compare_latest_to_previous_high,
    filter_apartment_records,
    format_manwon,
    iterate_months_back,
    parse_trade_records,
)


SAMPLE_XML = """
<response>
  <header>
    <resultCode>00</resultCode>
    <resultMsg>NORMAL SERVICE.</resultMsg>
  </header>
  <body>
    <items>
      <item>
        <aptNm>테스트아파트</aptNm>
        <excluUseAr>84.96</excluUseAr>
        <dealAmount>145,000</dealAmount>
        <dealYear>2024</dealYear>
        <dealMonth>11</dealMonth>
        <dealDay>20</dealDay>
        <floor>12</floor>
        <jibun>101</jibun>
        <roadNm>테스트로</roadNm>
      </item>
      <item>
        <aptNm>테스트아파트</aptNm>
        <excluUseAr>84.96</excluUseAr>
        <dealAmount>138,000</dealAmount>
        <dealYear>2024</dealYear>
        <dealMonth>05</dealMonth>
        <dealDay>03</dealDay>
        <floor>15</floor>
        <jibun>101</jibun>
        <roadNm>테스트로</roadNm>
      </item>
      <item>
        <aptNm>테스트아파트</aptNm>
        <excluUseAr>59.98</excluUseAr>
        <dealAmount>99,000</dealAmount>
        <dealYear>2024</dealYear>
        <dealMonth>12</dealMonth>
        <dealDay>01</dealDay>
        <floor>7</floor>
        <jibun>101</jibun>
        <roadNm>테스트로</roadNm>
      </item>
    </items>
  </body>
</response>
""".encode("utf-8")


class RealEstateCompareTests(unittest.TestCase):
    def test_parse_and_compare_latest_to_previous_high(self) -> None:
        records = parse_trade_records(SAMPLE_XML, lawd_code="11680")
        target_records = filter_apartment_records(records, "테스트아파트", Decimal("84.96"))

        result = compare_latest_to_previous_high(target_records)

        self.assertEqual(result.latest.price_manwon, 145000)
        self.assertIsNotNone(result.previous_high)
        assert result.previous_high is not None
        self.assertEqual(result.previous_high.price_manwon, 138000)
        self.assertEqual(result.difference_manwon, 7000)

    def test_iterate_months_back_descending(self) -> None:
        months = list(iterate_months_back(date(2025, 2, 1), 4))
        self.assertEqual(months, ["202502", "202501", "202412", "202411"])

    def test_format_manwon(self) -> None:
        self.assertEqual(format_manwon(145000), "14억 5,000만원")
        self.assertEqual(format_manwon(20000), "2억원")
        self.assertEqual(format_manwon(9500), "9,500만원")


if __name__ == "__main__":
    unittest.main()
