#!/usr/bin/env python3
"""Collect AI Times article titles from the first ten list pages."""

from __future__ import annotations

import csv
import os
import random
import ssl
import sys
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen


BASE_URL = "https://www.aitimes.com/news/articleList.html"
OUTPUT_PATH = Path(__file__).resolve().with_name("news_aitimes.csv")
FIELDS = ["제목", "날짜", "기자", "링크"]
PAGE_COUNT = 10
REQUEST_PAUSE_SECONDS = 1.0
MAX_ATTEMPTS = 4
TIMEOUT_SECONDS = 30
_last_request_started: float | None = None
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


def clean_text(value: str) -> str:
    return " ".join(value.split())


def parse_article_date(value: str) -> str:
    """Format the full publication timestamp read from the article page."""
    value = clean_text(value)
    try:
        # The article page exposes article:published_time as ISO 8601, including
        # its local timezone offset (for example, 2026-12-03T15:15:15+09:00).
        published_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"상세 페이지의 게시 시각 형식을 확인할 수 없습니다: {value!r}") from exc
    return published_at.strftime("%Y-%m-%d %H:%M")


class ArticleListParser(HTMLParser):
    """Read title, byline and date from either list or webzine view markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.item_depth: int | None = None
        self.item: dict[str, Any] | None = None
        self.title_depth: int | None = None
        self.info_depth: int | None = None
        self.title_parts: list[str] = []
        self.info_parts: list[str] = []
        self.articles: list[dict[str, str]] = []

    @staticmethod
    def has_class(attrs: list[tuple[str, str | None]], name: str) -> bool:
        classes = dict(attrs).get("class") or ""
        return name in classes.split()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in VOID_TAGS:
            return
        self.depth += 1
        if tag == "li" and self.item is None and (
            self.has_class(attrs, "altlist-webzine-item")
            or self.has_class(attrs, "altlist-text-item")
        ):
            self.item_depth = self.depth
            self.item = {"url": "", "title": "", "info": []}

        if self.item is None:
            return
        if tag in {"h2", "h3"} and self.has_class(attrs, "altlist-subject"):
            self.title_depth = self.depth
            self.title_parts = []
        elif tag == "a" and self.title_depth is not None:
            href = dict(attrs).get("href") or ""
            if "articleView.html" in href:
                self.item["url"] = urljoin(BASE_URL, href)
        elif tag in {"div", "span"} and self.has_class(attrs, "altlist-info-item"):
            self.info_depth = self.depth
            self.info_parts = []

    def handle_data(self, data: str) -> None:
        if self.item is None:
            return
        if self.title_depth is not None:
            self.title_parts.append(data)
        if self.info_depth is not None:
            self.info_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self.item is not None:
            if self.info_depth == self.depth:
                self.item["info"].append(clean_text("".join(self.info_parts)))
                self.info_depth = None
                self.info_parts = []
            if self.title_depth == self.depth:
                self.item["title"] = clean_text("".join(self.title_parts))
                self.title_depth = None
                self.title_parts = []
            if self.item_depth == self.depth:
                info = self.item["info"]
                # The list view has category, author, date in that order.
                if self.item["url"] and self.item["title"] and len(info) >= 3:
                    self.articles.append(
                        {
                            "제목": self.item["title"],
                            "기자": info[1],
                            "날짜 원문": info[2],
                            "링크": self.item["url"],
                        }
                    )
                self.item = None
                self.item_depth = None
                self.title_depth = None
                self.info_depth = None
        self.depth = max(0, self.depth - 1)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # HTMLParser normally emits both start and end callbacks for <img />.
        # Void elements must not change the nesting depth of a list item.
        if tag in VOID_TAGS:
            return
        super().handle_startendtag(tag, attrs)


def decode_response(body: bytes, charset: str | None) -> str:
    for encoding in (charset, "utf-8", "euc-kr"):
        if not encoding:
            continue
        try:
            return body.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    raise ValueError("페이지 문자 인코딩을 판별할 수 없습니다.")


class ArticleDateParser(HTMLParser):
    """Extract the full publication timestamp from article metadata."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.published_at = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        values = dict(attrs)
        if values.get("property") == "article:published_time":
            self.published_at = values.get("content") or ""


def create_ssl_context() -> ssl.SSLContext:
    """Use Python's bundle, with macOS system bundle as a verified fallback."""
    default_paths = ssl.get_default_verify_paths()
    if (default_paths.cafile and Path(default_paths.cafile).is_file()) or (
        default_paths.capath and Path(default_paths.capath).is_dir()
    ):
        return ssl.create_default_context()
    macos_bundle = Path("/etc/ssl/cert.pem")
    if macos_bundle.is_file():
        return ssl.create_default_context(cafile=str(macos_bundle))
    return ssl.create_default_context()


def fetch_html(url: str) -> str:
    """Fetch one page, spacing all HTTP requests and retrying transient errors."""
    global _last_request_started
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if _last_request_started is not None:
            elapsed = time.monotonic() - _last_request_started
            time.sleep(max(0.0, REQUEST_PAUSE_SECONDS - elapsed))
        _last_request_started = time.monotonic()
        try:
            with urlopen(
                request,
                timeout=TIMEOUT_SECONDS,
                context=create_ssl_context(),
            ) as response:
                body = response.read()
                charset = response.headers.get_content_charset()
            return decode_response(body, charset)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS:
                break
            delay = max(REQUEST_PAUSE_SECONDS, min(2 ** (attempt - 1), 8))
            delay += random.random() * 0.25
            print(
                f"  요청 실패 ({attempt}/{MAX_ATTEMPTS}): {exc}; "
                f"{delay:.1f}초 후 재시도",
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError(f"페이지 요청이 실패했습니다 ({url}): {last_error}")


def fetch_page(page_number: int) -> str:
    query = urlencode({"page": page_number, "view_type": "sm"})
    return fetch_html(f"{BASE_URL}?{query}")


def fetch_article_date(url: str) -> str:
    parser = ArticleDateParser()
    parser.feed(fetch_html(url))
    parser.close()
    if not parser.published_at:
        raise ValueError(f"상세 페이지에서 article:published_time을 찾지 못했습니다: {url}")
    return parse_article_date(parser.published_at)


def parse_page(html: str) -> list[dict[str, str]]:
    parser = ArticleListParser()
    parser.feed(html)
    parser.close()
    rows = []
    for article in parser.articles:
        rows.append(
            {
                "제목": article["제목"],
                "날짜": "",
                "기자": article["기자"],
                "링크": article["링크"],
            }
        )
    if not rows:
        raise ValueError("기사 목록을 찾지 못했습니다. 페이지 구조가 바뀌었을 수 있습니다.")
    return rows


def load_existing(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    rows: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(FIELDS).issubset(reader.fieldnames):
            raise ValueError(f"기존 CSV 열이 예상과 다릅니다: {path}")
        for row in reader:
            link = (row.get("링크") or "").strip()
            if link:
                rows[link] = {field: (row.get(field) or "").strip() for field in FIELDS}
    return rows


def save_checkpoint(path: Path, rows: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows.values())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def main() -> int:
    existing = load_existing(OUTPUT_PATH)
    # Create a valid checkpoint immediately so a first-run interruption leaves
    # a usable CSV, and a later run can resume by article link.
    save_checkpoint(OUTPUT_PATH, existing)
    print(f"저장 파일: {OUTPUT_PATH}", flush=True)
    print(f"기존 기사 {len(existing)}개는 링크 기준으로 중복 저장하지 않습니다.", flush=True)

    new_count = 0
    for page_number in range(1, PAGE_COUNT + 1):
        html = fetch_page(page_number)
        articles = parse_page(html)
        page_new = 0
        for article_index, article in enumerate(articles, start=1):
            link = article["링크"]
            if link not in existing or not existing[link]["날짜"]:
                print(
                    f"  기사 [{article_index}/{len(articles)}] 게시 시각 확인 중",
                    flush=True,
                )
                article["날짜"] = fetch_article_date(link)
                is_new_article = link not in existing
                existing[link] = article
                page_new += int(is_new_article)
                # Preserve progress even if the connection drops mid-page.
                save_checkpoint(OUTPUT_PATH, existing)
        new_count += page_new
        save_checkpoint(OUTPUT_PATH, existing)
        print(
            f"페이지 [{page_number}/{PAGE_COUNT}] {len(articles)}개 확인, "
            f"신규 {page_new}개 저장, 누적 {len(existing)}개",
            flush=True,
        )

    print(f"완료: 신규 {new_count}개 수집, CSV 총 {len(existing)}개 기사", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("중단되었습니다. 저장된 자료는 보존되어 다음 실행에서 이어집니다.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"수집 실패: {exc}", file=sys.stderr)
        print("이미 저장된 자료는 CSV에 보존되어 있습니다.", file=sys.stderr)
        raise SystemExit(1)
