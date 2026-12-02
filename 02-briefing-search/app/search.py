"""기사 검색 로직 — 순수 함수만 둔다(AWS 호출 없음). tests/test_search.py 가 가짜 데이터로 검증한다.

규칙
- 키워드는 공백으로 나눈다. **모든 단어**가 들어 있어야 맞는 것으로 본다(AND).
- 찾는 곳 = 헤드라인 + 원문 제목 + 기사 주소. 대소문자와 전각/반각 차이는 무시한다.
- 영문·숫자 단어는 **낱말의 앞부분**부터 맞아야 한다 — `code` 는 `Code와` · `codex` 에 맞고 `decoder` 에는 맞지 않는다.
  한글이 든 단어는 어디에 있든 맞는다 — 한국어는 붙여 쓰는 말(`멀티에이전트`)이 많아서다.
- 같은 기사(source_id)가 여러 날 원장에 있으면 **처음 보낸 날** 한 건만 남긴다.
- 정렬 = 최신순(같은 날은 헤드라인 순).
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

DEFAULT_DAYS, MAX_DAYS = 30, 365
DEFAULT_LIMIT, MAX_LIMIT = 20, 50
MAX_WORDS = 8


class QueryError(ValueError):
    """입력이 잘못됐다 — 메시지를 그대로 사용자에게 보여 줘도 된다."""


def normalize(text: str) -> str:
    """비교용 문자열 — 전각/반각을 맞추고(NFKC) 대소문자를 없앤다(casefold)."""
    return unicodedata.normalize("NFKC", text or "").casefold()


def tokenize(keywords: str) -> list[str]:
    """키워드를 단어 목록으로 — 중복은 빼고 순서는 지킨다."""
    tokens = list(dict.fromkeys(normalize(keywords).split()))
    if not tokens:
        raise QueryError("keywords must contain at least one word")
    if len(tokens) > MAX_WORDS:
        raise QueryError(f"use at most {MAX_WORDS} words; every word must match, so fewer words find more")
    return tokens


def contains(haystack: str, token: str) -> bool:
    """정규화한 글(haystack)에 단어(token)가 있는가 — 영문·숫자 단어는 낱말 앞부분부터, 그 밖은 어디든."""
    if token.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(token), haystack) is not None
    return token in haystack


def host(url: str) -> str:
    """기사 주소에서 발행처 도메인만 — 예: https://www.anthropic.com/news/x → anthropic.com"""
    netloc = urlsplit(url or "").netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc


def first_delivery(entries: list[dict]) -> list[dict]:
    """같은 기사가 여러 번 기록돼 있으면 가장 이른 발송일의 항목만 남긴다."""
    first: dict[str, dict] = {}
    for e in entries:
        cur = first.get(e["source_id"])
        if cur is None or e["run_date"] < cur["run_date"]:
            first[e["source_id"]] = e
    return list(first.values())


def search(entries: list[dict], meta: dict[str, dict], keywords: str, *,
           limit: int = DEFAULT_LIMIT, offset: int = 0) -> dict:
    """원장 항목에서 키워드에 맞는 기사를 골라 한 쪽(page)을 돌려준다.

    entries = [{run_date, source_id, decision, headline}, …]   (원장)
    meta    = {source_id: {"url": …, "title": …}}              (원문 저장소 — 없는 기사는 주소 없이 나온다)
    """
    if not 1 <= limit <= MAX_LIMIT:
        raise QueryError(f"limit must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise QueryError("offset must be 0 or greater")
    tokens = tokenize(keywords)

    hits = []
    for e in first_delivery(entries):
        m = meta.get(e["source_id"], {})
        url = m.get("url", "")
        haystack = normalize(" ".join((e.get("headline", ""), m.get("title", ""), url)))
        if all(contains(haystack, t) for t in tokens):
            hits.append({
                "headline": e.get("headline", ""),
                "run_date": e.get("run_date", ""),
                "decision": e.get("decision", ""),
                "url": url,
                "source": host(url),
            })
    hits.sort(key=lambda h: h["headline"])                 # 둘째 기준: 헤드라인
    hits.sort(key=lambda h: h["run_date"], reverse=True)   # 첫째 기준: 최신순(정렬이 안정적이라 둘째 기준이 유지된다)

    page = hits[offset:offset + limit]
    return {
        "total": len(hits),
        "offset": offset,
        "returned": len(page),
        "has_more": offset + len(page) < len(hits),
        "items": page,
    }
