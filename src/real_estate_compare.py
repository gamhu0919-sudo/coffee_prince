from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, List, Optional
from urllib.parse import urlencode
from urllib.request import urlopen
import xml.etree.ElementTree as ET

API_URL = "http://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
DEFAULT_MONTH_RANGE = 36


@dataclass(frozen=True)
class TradeRecord:
    apartment_name: str
    lawd_code: str
    deal_date: date
    area_m2: Decimal
    floor: Optional[int]
    price_manwon: int
    jibun: str
    road_name: str

    @property
    def price_won(self) -> int:
        return self.price_manwon * 10_000


@dataclass(frozen=True)
class ComparisonResult:
    latest: TradeRecord
    previous_high: Optional[TradeRecord]

    @property
    def difference_manwon(self) -> Optional[int]:
        if self.previous_high is None:
            return None
        return self.latest.price_manwon - self.previous_high.price_manwon

    @property
    def difference_percent(self) -> Optional[Decimal]:
        if self.previous_high is None or self.previous_high.price_manwon == 0:
            return None
        diff = Decimal(self.latest.price_manwon - self.previous_high.price_manwon)
        return (diff / Decimal(self.previous_high.price_manwon)) * Decimal("100")


class ApiError(RuntimeError):
    pass


class RealEstateApiClient:
    def __init__(self, service_key: str, api_url: str = API_URL) -> None:
        self.service_key = service_key
        self.api_url = api_url

    def fetch_month(self, lawd_code: str, deal_ym: str, num_rows: int = 1000) -> list[TradeRecord]:
        query = urlencode(
            {
                "serviceKey": self.service_key,
                "LAWD_CD": lawd_code,
                "DEAL_YMD": deal_ym,
                "pageNo": 1,
                "numOfRows": num_rows,
            }
        )
        with urlopen(f"{self.api_url}?{query}") as response:
            payload = response.read()
        return parse_trade_records(payload, lawd_code=lawd_code)



def parse_trade_records(xml_bytes: bytes, lawd_code: str) -> list[TradeRecord]:
    root = ET.fromstring(xml_bytes)
    result_code = root.findtext(".//header/resultCode")
    result_msg = root.findtext(".//header/resultMsg")
    if result_code and result_code != "00":
        raise ApiError(f"API 오류: {result_code} {result_msg or ''}".strip())

    records: list[TradeRecord] = []
    for item in root.findall(".//item"):
        apartment_name = clean_text(item.findtext("aptNm"))
        area = Decimal(clean_numeric_text(item.findtext("excluUseAr"), allow_decimal=True) or "0")
        price_manwon = int(clean_numeric_text(item.findtext("dealAmount")) or "0")
        deal_year = int(clean_numeric_text(item.findtext("dealYear")) or "0")
        deal_month = int(clean_numeric_text(item.findtext("dealMonth")) or "0")
        deal_day = int(clean_numeric_text(item.findtext("dealDay")) or "0")
        floor_text = clean_numeric_text(item.findtext("floor"))
        floor = int(floor_text) if floor_text else None
        jibun = clean_text(item.findtext("jibun"))
        road_name = clean_text(item.findtext("roadNm"))

        if not apartment_name or not price_manwon or not deal_year or not deal_month or not deal_day:
            continue

        records.append(
            TradeRecord(
                apartment_name=apartment_name,
                lawd_code=lawd_code,
                deal_date=date(deal_year, deal_month, deal_day),
                area_m2=area,
                floor=floor,
                price_manwon=price_manwon,
                jibun=jibun,
                road_name=road_name,
            )
        )
    return records



def clean_text(value: Optional[str]) -> str:
    return (value or "").strip()



def clean_numeric_text(value: Optional[str], allow_decimal: bool = False) -> str:
    text = clean_text(value).replace(",", "")
    allowed = set("0123456789.-" if allow_decimal else "0123456789-")
    return "".join(ch for ch in text if ch in allowed)



def iterate_months_back(end_month: date, month_count: int) -> Iterable[str]:
    year = end_month.year
    month = end_month.month
    for _ in range(month_count):
        yield f"{year:04d}{month:02d}"
        month -= 1
        if month == 0:
            month = 12
            year -= 1



def filter_apartment_records(
    records: Iterable[TradeRecord],
    apartment_name: str,
    area_m2: Optional[Decimal] = None,
    area_tolerance: Decimal = Decimal("0.5"),
) -> list[TradeRecord]:
    matched = [record for record in records if record.apartment_name == apartment_name]
    if area_m2 is None:
        return matched
    return [record for record in matched if abs(record.area_m2 - area_m2) <= area_tolerance]



def compare_latest_to_previous_high(records: Iterable[TradeRecord]) -> ComparisonResult:
    ordered = sorted(
        records,
        key=lambda record: (record.deal_date, record.price_manwon, record.floor or -999),
    )
    if not ordered:
        raise ValueError("비교할 거래 기록이 없습니다.")

    latest = ordered[-1]
    previous_candidates = ordered[:-1]
    previous_high = max(previous_candidates, key=lambda record: record.price_manwon, default=None)
    return ComparisonResult(latest=latest, previous_high=previous_high)



def format_manwon(value: int) -> str:
    eok, rem = divmod(value, 10_000)
    if eok and rem:
        return f"{eok}억 {rem:,}만원"
    if eok:
        return f"{eok}억원"
    return f"{rem:,}만원"



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="국토교통부 아파트 실거래가 API로 직전 최고가와 최신 거래가를 비교합니다."
    )
    parser.add_argument("--lawd-code", required=True, help="법정동 코드 앞 5자리. 예: 11680")
    parser.add_argument("--apt-name", required=True, help="단지명. API 응답의 aptNm 과 정확히 일치해야 합니다.")
    parser.add_argument(
        "--area-m2",
        type=Decimal,
        help="전용면적(㎡). 같은 단지 내 다른 평형을 제외하고 싶을 때 사용합니다.",
    )
    parser.add_argument(
        "--months",
        type=int,
        default=DEFAULT_MONTH_RANGE,
        help=f"조회할 최근 개월 수. 기본값: {DEFAULT_MONTH_RANGE}",
    )
    parser.add_argument(
        "--service-key",
        default=os.getenv("PUBLIC_DATA_API_KEY"),
        help="공공데이터포털 서비스키. 미지정 시 PUBLIC_DATA_API_KEY 환경변수를 사용합니다.",
    )
    parser.add_argument(
        "--end-month",
        default=None,
        help="조회 종료 기준월(YYYY-MM). 미지정 시 현재 UTC 월을 사용합니다.",
    )
    return parser



def resolve_end_month(end_month_arg: Optional[str]) -> date:
    if not end_month_arg:
        today = date.today()
        return date(today.year, today.month, 1)
    year_str, month_str = end_month_arg.split("-", maxsplit=1)
    return date(int(year_str), int(month_str), 1)



def run(args: argparse.Namespace) -> int:
    if not args.service_key:
        print("오류: --service-key 또는 PUBLIC_DATA_API_KEY 환경변수가 필요합니다.", file=sys.stderr)
        return 1

    end_month = resolve_end_month(args.end_month)
    client = RealEstateApiClient(service_key=args.service_key)

    all_records: list[TradeRecord] = []
    for ym in iterate_months_back(end_month, args.months):
        all_records.extend(client.fetch_month(args.lawd_code, ym))

    filtered = filter_apartment_records(all_records, args.apt_name, args.area_m2)
    if not filtered:
        print("조건에 맞는 거래 내역이 없습니다. 단지명/면적/조회 기간을 확인해 주세요.", file=sys.stderr)
        return 1

    result = compare_latest_to_previous_high(filtered)
    latest = result.latest

    print(f"단지명: {latest.apartment_name}")
    print(f"법정동코드: {latest.lawd_code}")
    print(f"최신 거래일: {latest.deal_date.isoformat()}")
    print(f"최신 거래가: {format_manwon(latest.price_manwon)}")
    print(f"전용면적: {latest.area_m2}㎡")
    if latest.floor is not None:
        print(f"층: {latest.floor}층")
    if latest.road_name:
        print(f"도로명: {latest.road_name}")
    if latest.jibun:
        print(f"지번: {latest.jibun}")

    if result.previous_high is None:
        print("비교 대상이 되는 이전 거래가 없어 직전 최고가를 계산할 수 없습니다.")
        return 0

    previous_high = result.previous_high
    print(f"직전 최고가 거래일: {previous_high.deal_date.isoformat()}")
    print(f"직전 최고가: {format_manwon(previous_high.price_manwon)}")

    difference = result.difference_manwon
    difference_pct = result.difference_percent
    if difference is None or difference == 0:
        direction = "보합"
    elif difference > 0:
        direction = "상승"
    else:
        direction = "하락"
    print(f"차이: {format_manwon(abs(difference or 0))} {direction}")
    if difference_pct is not None:
        print(f"변동률: {abs(difference_pct):.2f}% {direction}")
    return 0



def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return run(args)
    except ApiError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
