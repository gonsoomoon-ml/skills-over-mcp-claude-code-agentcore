"""briefing-search MCP 서버 — 스킬 1개(article-search) + 도구 1개(search_articles).

데일리 브리핑으로 보낸 기사를 키워드로 찾는다. 원장(DynamoDB)을 읽기만 한다.
로컬과 AgentCore Runtime 에서 같은 파일을 쓴다(0.0.0.0:8000/mcp · GET /ping). Runtime 에서는 main.py 라는 이름으로 실행된다.

환경 변수
  LEDGER_USER_ID  (필수) 누구의 원장을 읽을지 — 배포할 때 넣는다(코드에 적지 않는다)
  LEDGER_TABLE · SOURCE_TABLE · BRIEFING_REGION · LEDGER_CACHE_SECONDS  (선택 — 아래 기본값)
"""
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.skills.provider import SkillsDirectoryProvider
from pydantic import BaseModel, Field
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse

import search as engine
from ledger import LedgerReader

mcp = FastMCP("briefing-search")
mcp.add_provider(SkillsDirectoryProvider(Path(__file__).parent / "skills"))


class Article(BaseModel):
    headline: str
    run_date: str = Field(description="UTC date (YYYY-MM-DD) of the briefing run that delivered this article")
    decision: str = Field(description="Verification result: PUBLISH (passed) or QUARANTINE (flagged)")
    url: str = Field(description="Original article URL; empty if unknown")
    source: str = Field(description="Publisher domain, taken from the URL")


class SearchResult(BaseModel):
    total: int = Field(description="Number of matching articles in the searched period")
    returned: int
    offset: int
    has_more: bool = Field(description="True if more matches exist after this page; call again with offset=offset+returned")
    days: int
    since: str = Field(description="First UTC date included in the search")
    items: list[Article]
    hint: str = Field(default="", description="Advice on what to try next when nothing matched")


_reader: LedgerReader | None = None


def reader() -> LedgerReader:
    """원장 리더를 처음 쓸 때 한 번 만든다 — 설정이 없으면 도구만 실패하고 서버(스킬 전달)는 계속 돈다."""
    global _reader
    if _reader is None:
        user_id = os.environ.get("LEDGER_USER_ID", "")
        if not user_id:
            raise ToolError("The server is not configured (LEDGER_USER_ID is missing).")
        _reader = LedgerReader(
            user_id=user_id,
            ledger_table=os.environ.get("LEDGER_TABLE", "briefing-ledger"),
            source_table=os.environ.get("SOURCE_TABLE", "briefing-source-store"),
            region=os.environ.get("BRIEFING_REGION", "us-east-1"),
            ttl_seconds=float(os.environ.get("LEDGER_CACHE_SECONDS", "300")),
        )
    return _reader


def log(event: str, **fields) -> None:
    """한 줄 JSON 로그 — 검색어나 본문은 남기지 않는다(건수와 걸린 시간만)."""
    print(event + " " + json.dumps({"t": time.strftime("%H:%M:%S", time.gmtime()), **fields}, ensure_ascii=False), flush=True)


@mcp.tool
def search_articles(
    keywords: Annotated[str, Field(description="1-3 distinctive words separated by spaces. Every word must appear in the "
                                               "headline, title or URL (case-insensitive). Korean or English.")],
    days: Annotated[int, Field(ge=1, le=engine.MAX_DAYS, description="How many days back to search")] = engine.DEFAULT_DAYS,
    limit: Annotated[int, Field(ge=1, le=engine.MAX_LIMIT, description="Maximum articles to return")] = engine.DEFAULT_LIMIT,
    offset: Annotated[int, Field(ge=0, description="Skip this many matches (for the next page)")] = 0,
) -> SearchResult:
    """Search articles that were delivered in the daily AI briefing, newest first.

    Returns headline, run date (UTC), verification decision, URL and publisher domain for each match.
    Headlines are mixed Korean and English, so search in both languages when needed.
    """
    started = time.time()
    since = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=days)).isoformat()
    try:
        entries = reader().entries(since)
        meta = reader().source_meta(e["source_id"] for e in entries)
        found = engine.search(entries, meta, keywords, limit=limit, offset=offset)
    except engine.QueryError as e:
        raise ToolError(str(e)) from e
    except ToolError:
        raise
    except Exception as e:  # 내부 오류의 자세한 내용은 로그에만 남긴다
        log("SEARCH-ERROR", error=type(e).__name__, ms=round((time.time() - started) * 1000))
        raise ToolError("The briefing ledger could not be read. Try again in a moment.") from e

    hint = ""
    if found["total"] == 0:
        hint = (f"No match in the last {days} days. Try fewer or different words, the other language "
                f"(Korean/English), or a larger `days` (max {engine.MAX_DAYS}).")
    log("SEARCH", words=len(engine.tokenize(keywords)), days=days, scanned=len(entries), total=found["total"],
        returned=found["returned"], ms=round((time.time() - started) * 1000))
    return SearchResult(days=days, since=since, hint=hint, **found)


@mcp.custom_route("/ping", methods=["GET"])
async def ping(request: Request) -> JSONResponse:
    return JSONResponse({"status": "healthy"})


class RequestLog:
    """도착한 MCP 요청을 한 줄씩 찍는다 — 호출 이름과 걸린 시간만(헤더와 본문은 남기지 않는다)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        chunks: list[bytes] = []

        async def recv():
            msg = await receive()
            if msg["type"] == "http.request":
                chunks.append(msg.get("body", b""))
            return msg

        started = time.time()
        try:
            await self.app(scope, recv, send)
        finally:
            try:
                rpc = json.loads(b"".join(chunks)).get("method")
            except Exception:
                rpc = None
            if rpc and rpc != "ping":  # Runtime 의 상태 확인(ping)은 1초마다 와서 로그를 덮으므로 뺀다
                log("WIRE", rpc=rpc, **{"mcp-name": headers.get("mcp-name"), "proto": headers.get("mcp-protocol-version")},
                    open_seconds=round(time.time() - started, 1))


if __name__ == "__main__":
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        path="/mcp",
        stateless_http=True,
        middleware=[Middleware(RequestLog)],
        show_banner=False,
    )
