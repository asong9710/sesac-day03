#!/usr/bin/env python3
"""Collect Starbucks Korea store data with resumable CSV checkpoints."""

from __future__ import annotations

import csv
import os
import random
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests


BASE_URL = "https://www.starbucks.co.kr"
STORE_FINDER_URL = f"{BASE_URL}/store/store_map.do"
SIDO_API = f"{BASE_URL}/store/getSidoList.do"
STORE_API = f"{BASE_URL}/store/getStore.do"
OUTPUT_PATH = Path(__file__).resolve().with_name("starbucks_stores.csv")
REGION_RESULT_LIMIT = 1000
MAX_ATTEMPTS = 5
REQUEST_PAUSE_SECONDS = 0.25

FIELDS = [
    "매장코드",
    "사업장코드",
    "매장명",
    "시도코드",
    "시도",
    "구군코드",
    "구군",
    "지번주소",
    "도로명주소",
    "전화번호",
    "딜리버스전화번호",
    "팩스",
    "위도",
    "경도",
    "개점일",
    "신규매장표시",
    "매장특성코드",
    "매장특성",
    "사이렌오더",
    "장애인편의시설",
    "주차정보",
    "매장구역",
    "매장구역코드",
    "대표이미지URL",
    "추가이미지URL",
    "공지",
    "지도설명",
]

FEATURE_LABELS = {
    "T03": "스타벅스 리저브™",
    "T01": "드라이브 스루",
    "T27": "워크스루",
    "T12": "커뮤니티 스토어",
    "T09": "주차",
    "T30": "블론드",
    "T05": "피지오",
    "T22": "나이트로 콜드 브루 커피",
    "T21": "현금없는 매장",
    "T36": "식약처 위생등급제 인증",
    "T43": "딜리버스",
    "Z9999": "21시 이후 영업 종료 매장",
    "T64": "패스트 서브",
    "P03": "Dog Hook",
    "P04": "텀블러 세척기",
    "P02": "펫 존 매장",
    "P10": "공항내",
    "P50": "해안가",
    "P20": "대학가",
    "P60": "터미널/기차역",
    "P30": "리조트",
    "P70": "병원",
    "P40": "입점",
    "P80": "지하철 인접",
    "P90": "공기청정기",
    "P01": "전기차충전소",
}


def api_list(payload: Any, endpoint: str) -> list[dict[str, Any]]:
    """Extract the list shape used by Starbucks' store APIs."""
    if isinstance(payload, list):
        result = payload
    elif isinstance(payload, dict):
        result = payload.get("list") or payload.get("data")
    else:
        result = None
    if not isinstance(result, list):
        raise ValueError(f"{endpoint} 응답에서 매장 목록을 찾지 못했습니다: {str(payload)[:300]}")
    return [item for item in result if isinstance(item, dict)]


def post_json(session: requests.Session, endpoint: str, data: dict[str, str]) -> Any:
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = session.post(endpoint, data=data, timeout=(10, 40))
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS:
                break
            delay = min(2 ** (attempt - 1), 16) + random.random() * 0.5
            print(f"  요청 실패 ({attempt}/{MAX_ATTEMPTS}): {exc}; {delay:.1f}초 후 재시도", flush=True)
            time.sleep(delay)
    raise RuntimeError(f"API 요청이 {MAX_ATTEMPTS}회 실패했습니다: {last_error}")


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Referer": STORE_FINDER_URL,
            "Origin": BASE_URL,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        }
    )
    # Establish the same first-party session as a browser visiting the store finder.
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = session.get(STORE_FINDER_URL, timeout=(10, 40))
            response.raise_for_status()
            return session
        except requests.RequestException as exc:
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(f"매장찾기 페이지 접속 실패: {exc}") from exc
            time.sleep(min(2 ** (attempt - 1), 16))
    return session


def get_regions(session: requests.Session) -> list[dict[str, Any]]:
    payload = post_json(session, SIDO_API, {"rndCod": uuid.uuid4().hex[:12]})
    regions = api_list(payload, SIDO_API)
    if not regions:
        raise RuntimeError("시도 목록이 비어 있어 수집을 중단합니다.")
    return regions


def collect_region(session: requests.Session, region_code: str) -> list[dict[str, Any]]:
    rnd = uuid.uuid4().hex[:12]
    params = {
        "in_biz_cds": "0",
        "in_scodes": "0",
        "ins_lat": "37.56682",
        "ins_lng": "126.97865",
        "search_text": "",
        "p_sido_cd": region_code,
        "p_gugun_cd": "",
        "isError": "true",
        "in_distance": "0",
        "in_biz_cd": "",
        "iend": str(REGION_RESULT_LIMIT),
        "searchType": "C",
        "set_date": "",
        "rndCod": rnd,
    }
    payload = post_json(session, f"{STORE_API}?r={rnd}", params)
    stores = api_list(payload, STORE_API)
    if len(stores) >= REGION_RESULT_LIMIT:
        raise RuntimeError(
            f"시도코드 {region_code} 응답이 {REGION_RESULT_LIMIT}건 한도에 도달했습니다. "
            "누락 방지를 위해 저장하지 않았습니다. 구군 단위 분할 수집이 필요합니다."
        )
    return stores


def csv_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def image_url(path: Any) -> str:
    value = csv_value(path)
    return urljoin(BASE_URL + "/", value) if value else ""


def to_row(store: dict[str, Any]) -> dict[str, str]:
    codes_raw = csv_value(store.get("theme_state"))
    codes = [code.strip() for code in codes_raw.replace(",", "@").split("@") if code.strip()]
    return {
        "매장코드": csv_value(store.get("s_code")),
        "사업장코드": csv_value(store.get("s_biz_code")),
        "매장명": csv_value(store.get("s_name")),
        "시도코드": csv_value(store.get("sido_code")),
        "시도": csv_value(store.get("sido_name")),
        "구군코드": csv_value(store.get("gugun_code")),
        "구군": csv_value(store.get("gugun_name")),
        "지번주소": csv_value(store.get("addr")),
        "도로명주소": csv_value(store.get("doro_address")),
        "전화번호": csv_value(store.get("tel")),
        "딜리버스전화번호": csv_value(store.get("deliv_store_tel")),
        "팩스": csv_value(store.get("fax")),
        "위도": csv_value(store.get("lat")),
        "경도": csv_value(store.get("lot")),
        "개점일": csv_value(store.get("open_dt")),
        "신규매장표시": csv_value(store.get("new_icon") or store.get("new_state")),
        "매장특성코드": "|".join(codes),
        "매장특성": "|".join(FEATURE_LABELS.get(code, code) for code in codes),
        "사이렌오더": csv_value(store.get("my_siren_order_store_yn")),
        "장애인편의시설": csv_value(store.get("whcroad_yn")),
        "주차정보": csv_value(store.get("park_info")),
        "매장구역": csv_value(store.get("store_area_name")),
        "매장구역코드": csv_value(store.get("store_area_code")),
        "대표이미지URL": image_url(store.get("defaultimage")),
        "추가이미지URL": image_url(store.get("etcimage")),
        "공지": csv_value(store.get("notice")),
        "지도설명": csv_value(store.get("map_desc")),
    }


def load_existing(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise RuntimeError(
                f"기존 CSV의 열 구성이 현재 수집기와 다릅니다: {path}\n"
                "기존 자료를 덮어쓰지 않도록 중단했습니다. 파일을 별도로 백업한 뒤 확인하세요."
            )
        rows: dict[str, dict[str, str]] = {}
        for row in reader:
            code = (row.get("매장코드") or "").strip()
            if code:
                rows[code] = {field: row.get(field, "") or "" for field in FIELDS}
        return rows


def save_checkpoint(path: Path, rows: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            for code in sorted(rows, key=lambda item: (not item.isdigit(), int(item) if item.isdigit() else item)):
                writer.writerow(rows[code])
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def first_value(record: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = csv_value(record.get(key))
        if value:
            return value
    return ""


def main() -> int:
    existing = load_existing(OUTPUT_PATH)
    save_checkpoint(OUTPUT_PATH, existing)  # Ensure an interrupted first run leaves a valid CSV.
    print(f"저장 파일: {OUTPUT_PATH}", flush=True)
    print(f"기존 매장 {len(existing)}개는 ID 기준으로 건너뜁니다.", flush=True)

    session = new_session()
    regions = get_regions(session)
    total_new = 0
    for index, region in enumerate(regions, start=1):
        code = first_value(region, "sido_cd", "sido_code", "code")
        name = first_value(region, "sido_nm", "sido_name", "name") or code
        if not code:
            raise RuntimeError(f"시도 코드가 없는 API 응답입니다: {region}")

        # A region may have been fully saved by an earlier run. Still query it to
        # discover new stores, then append only previously unseen store IDs.
        stores = collect_region(session, code)
        added = 0
        for store in stores:
            row = to_row(store)
            store_id = row["매장코드"]
            if not store_id:
                raise RuntimeError(f"매장코드가 빠진 항목이 있습니다 (시도 {name}). 저장을 중단합니다.")
            if store_id not in existing:
                existing[store_id] = row
                added += 1

        save_checkpoint(OUTPUT_PATH, existing)
        total_new += added
        print(
            f"[{index}/{len(regions)}] {name}: API {len(stores)}개, 신규 저장 {added}개, 누적 {len(existing)}개",
            flush=True,
        )
        if index < len(regions):
            time.sleep(REQUEST_PAUSE_SECONDS)

    print(f"완료: 신규 {total_new}개 수집, CSV 총 {len(existing)}개 매장", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("중단되었습니다. 완료된 지역은 CSV에 저장되어 있어 다시 실행하면 이어서 수집합니다.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"수집 실패: {exc}", file=sys.stderr)
        print("이미 저장된 지역 데이터는 CSV에 보존되어 있습니다. 네트워크 복구 후 다시 실행하세요.", file=sys.stderr)
        raise SystemExit(1)
